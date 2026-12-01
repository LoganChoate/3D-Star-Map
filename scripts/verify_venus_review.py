"""Audit source coordinates, usable coverage and product terms before Venus modeling."""
import argparse
from hashlib import md5
import json
import math
from pathlib import Path
import re

from bs4 import BeautifulSoup
from netCDF4 import Dataset, chartostring
import numpy as np
import rasterio
from scipy.ndimage import map_coordinates

from fetch_venus_review import C3, GTDR, OBSERVATIONS, SMALL, sha, write_json

RADIUS_M = 6051000
METERS_PER_DEGREE = RADIUS_M * math.pi/180
CRATERS = ("mead","isabella","klenova")
CLOUD_CITATION = "Murakami, S., Ogohara, K., Takagi, M., Kashimura, H., Yamada, M., Kouyama, T., Horinouchi, T., and Imamura, T. (2025). Venus Climate Orbiter Akatsuki UVI Longitude-Latitude Map Data v1.1. ISAS/JAXA DARTS. https://doi.org/10.17597/isas.darts/vco-00016"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def html(path):
    return BeautifulSoup(path.read_bytes(),"html.parser")


def terms(cache):
    rows = {}
    for name,pds,expected in (("c3","mgn-v-rdrs-5-midr-c3-v1.0","None"),
                              ("gtdr","mgn-v-rdrs-5-gdr-topographic-v1.0","Please cite authors"),
                              ("fmap","mgn-v-rdrs-5-dim-v1.0","None")):
        source = html(cache/f"{name}.html")
        fields = {term.get_text(" ",strip=True):term.find_next_sibling("dd").get_text(" ",strip=True)
                  for term in source.select("dt") if term.find_next_sibling("dd")}
        nasa = html(cache/f"{name}-nasa.html").get_text(" ",strip=True)
        require(fields["Access Constraints"].lower()=="public domain" and fields["Use Constraints"]==expected,
                f"USGS product terms differ for {name}")
        require(pds in nasa.lower() and "publicdomain/label/1.0" in nasa.lower(),
                f"NASA terms or dataset identifier differ for {name}")
        rows[name] = {"identifier":pds.upper(),"status":"U.S. public domain",
                      "usgsTerms":SMALL[f"{name}.html"],"nasaTerms":SMALL[f"{name}-nasa.html"],
                      "usgsUseConstraint":expected}
    jaxa = html(cache/"uvi-license.html")
    require(any("creativecommons.org/licenses/by/4.0/" in a.get("href","") for a in jaxa.select("a[href]"))
            and "1.1" in jaxa.get_text(" ",strip=True) and "Rights Holder" in jaxa.get_text(" ",strip=True),
            "JAXA edition or reuse link differs")
    rows["cloud"] = {"status":"CC BY 4.0","license":"https://creativecommons.org/licenses/by/4.0/",
                     "terms":SMALL["uvi-license.html"],"citation":CLOUD_CITATION,
                     "derivativeRequirements":"Credit the dataset, link the license and identify changes. Retain the observation timestamp, 365 nm band and any masking or contrast changes."}
    return rows


def checked_metadata(cache, retrieval):
    names = [*SMALL,C3,GTDR]
    retained = {}
    for name in names:
        path = cache/name
        pin = retrieval[name]
        require(path.stat().st_size==pin["bytes"] and sha(path)==pin["sha256"],f"Local source changed: {name}")
        retained[name] = pin
    return retained


def tiff_grid(path, label, stamp):
    # Both published S3 objects use the same eight-MiB multipart boundaries.
    with path.open("rb") as stream:
        pieces = [md5(part,usedforsecurity=False).digest() for part in iter(lambda:stream.read(8*2**20),b"")]
    multipart = f'"{md5(b"".join(pieces),usedforsecurity=False).hexdigest()}-{len(pieces)}"'
    require(multipart==stamp["etag"],f"Archive multipart checksum mismatch for {path.name}")
    fields = label.read_text(encoding="utf-8")
    def scalar(name):
        return float(re.search(r"(?m)^\s*"+name+r"\s*=\s*(-?[\d.]+)",fields)[1])
    with rasterio.open(path) as src:
        t = src.transform
        crs = src.crs.to_dict()
        require(src.tags()["AREA_OR_POINT"]=="Area" and crs["proj"]=="eqc"
                and crs.get("lat_ts",0)==crs["lon_0"]==crs["x_0"]==crs["y_0"]==0
                and (crs.get("R") or crs.get("a"))==RADIUS_M and t.b==t.d==0 and t.a>0 and t.e<0,
                "Unexpected Venus map projection")
        require(path.name in fields and "PLANETOCENTRIC" in fields and
                re.search(r"POSITIVE_LONGITUDE_DIRECTION\s*=\s*EAST",fields)
                and scalar("LINES")==src.height and scalar("LINE_SAMPLES")==src.width,
                "Label does not identify the loaded raster")
        edge_x = -(scalar("SAMPLE_PROJECTION_OFFSET")+.5)*t.a
        edge_y = (scalar("LINE_PROJECTION_OFFSET")+.5)*abs(t.e)
        difference = max(abs(edge_x-t.c),abs(edge_y-t.f))/t.a
        require(difference<1e-5,"GeoTIFF and detached label origins disagree")
        nodata = int(src.nodata)
        raw = src.read(1)
        count = np.count_nonzero(raw!=nodata,axis=1)
        latitude = (t.f+t.e*(np.arange(src.height)+.5))/METERS_PER_DEGREE
        weights = np.cos(np.radians(latitude.clip(-90,90)))
        samples = raw[raw!=nodata]
        stats = {"shape":list(raw.shape),"boundsWestSouthEastNorthDeg":[v/METERS_PER_DEGREE for v in src.bounds],
                 "metersPerPixel":t.a,"nativeUnits":"radar display DN" if path.name==C3 else "m",
                 "nodata":nodata,"validSamples":int(count.sum()),"totalSamples":raw.size,
                 "validCellFraction":float(count.sum()/raw.size),"approxAreaFraction":float(np.dot(count,weights)/(weights.sum()*src.width)),
                 "valueRange":[int(samples.min()),int(samples.max())],"firstAndLastRowMeasuredFraction":[float(count[0]/src.width),float(count[-1]/src.width)],
                 "validLongitudeLatOrder":"planetocentric, east-positive; north-up pixels",
                 "pdsLabelOriginDeltaPixels":difference,"verifiedMultipartETag":multipart}
    return raw,t,stats


def gazetteer(cache, name):
    page = html(cache/f"{name}.html").get_text(" ",strip=True)
    fields = [float(re.search(label+r"\s+(-?[\d.]+)",page)[1]) for label in ("Center Longitude","Center Latitude","Diameter")]
    require("Planetocentric, +East, 0 - 360" in page and "Venus" in page, "Unexpected landmark coordinate system")
    return fields


def sample_map(raster, lon, lat, order=1):
    data,transform,meta = raster
    lon = (lon+180)%360-180
    rows = ((lat*METERS_PER_DEGREE-transform.f)/transform.e-.5)
    cols = ((lon*METERS_PER_DEGREE-transform.c)/transform.a-.5)
    coords = np.stack((rows,cols))
    values = map_coordinates(data,coords,order=order,mode="constant",cval=meta["nodata"],
                             output=np.float32,prefilter=False)
    valid = (rows>=0)&(rows<=data.shape[0]-1)&(cols>=0)&(cols<=data.shape[1]-1)&(values!=meta["nodata"])
    # For bilinear probes use the four source contributors as an explicit mask.
    if order==1:
        top = np.clip(np.floor(rows).astype(int),0,data.shape[0]-2)
        left = np.clip(np.floor(cols).astype(int),0,data.shape[1]-2)
        for dy,dx in ((0,0),(0,1),(1,0),(1,1)):
            valid &= data[top+dy,left+dx]!=meta["nodata"]
    return np.where(valid,values,np.nan)


def xyz_at(lon,lat,east_km,north_km):
    longitude,latitude = np.radians([lon,lat])
    angle = np.hypot(east_km,north_km)/(RADIUS_M/1000)
    azimuth = np.arctan2(east_km,north_km)
    destination_lat = np.arcsin(np.sin(latitude)*np.cos(angle)+np.cos(latitude)*np.sin(angle)*np.cos(azimuth))
    destination_lon = longitude+np.arctan2(np.sin(azimuth)*np.sin(angle)*np.cos(latitude),
                                          np.cos(angle)-np.sin(latitude)*np.sin(destination_lat))
    return np.degrees(destination_lon),np.degrees(destination_lat)


def shared_surface_coverage(radar, dem):
    image, radar_transform, radar_info = radar
    terrain, elevation_transform, elevation_info = dem
    x = elevation_transform.c + elevation_transform.a*(np.arange(terrain.shape[1])+.5)
    y = elevation_transform.f + elevation_transform.e*(np.arange(terrain.shape[0])+.5)
    radar_cols = np.floor((x-radar_transform.c)/radar_transform.a).astype(int)
    radar_rows = np.floor((y-radar_transform.f)/radar_transform.e).astype(int)
    require(min(radar_cols)>=0 and max(radar_cols)<image.shape[1]
            and min(radar_rows)>=0 and max(radar_rows)<image.shape[0],"Surface grids differ in domain")
    valid = np.empty(len(y),dtype=int)
    for row, mapped_row in enumerate(radar_rows):
        valid[row] = np.count_nonzero((image[mapped_row,radar_cols]!=radar_info["nodata"])
                                      &(terrain[row]!=elevation_info["nodata"]))
    weights = np.cos(y/RADIUS_M)
    return {"approxAreaFraction":float(np.dot(weights,valid)/(weights.sum()*terrain.shape[1])),
            "method":"Evaluate the C3 valid-pixel mask at all 33,554,432 GTDR V02 cell centers using each product's actual transform. Weight by latitude cell area."}


def compare_landmark(radar,dem,coords):
    lon,lat,diameter = coords
    half = diameter*.95
    east,north = np.meshgrid(np.linspace(-half,half,241),np.linspace(-half,half,241))
    radial = np.hypot(east,north)/(diameter/2)
    grid = xyz_at(lon,lat,east,north)
    photo,terrain = sample_map(radar,*grid),sample_map(dem,*grid)
    other_grid = xyz_at(lon+180,lat,east,north)
    wrong = sample_map(radar,*other_grid)
    affines = {}
    for label,raster in (("radar",radar),("elevation",dem)):
        t = raster[1]
        x,y = ((lon+180)%360-180)*METERS_PER_DEGREE,lat*METERS_PER_DEGREE
        col,row = ~t*(x,y)
        x1,y1 = t*(col,row)
        affines[label] = {"fractionalPixelCenterColumnRow":[col-.5,row-.5],
                          "roundTripResidualMeters":float(math.hypot(x-x1,y-y1))}
    bands = {"floor":(radial>=.12)&(radial<=.55),"rim":(radial>=.83)&(radial<=1.13),
             "plains":(radial>=1.36)&(radial<=1.72)}
    def summary(samples):
        return {label:{"validFraction":float(np.isfinite(samples[mask]).mean()),
                       "median":float(np.nanmedian(samples[mask])) if np.isfinite(samples[mask]).any() else None}
                for label,mask in bands.items()}
    # Preserve floor and rim measurements without treating them as surveyed control points.
    stats = {"camera":summary(photo),"elevation":summary(terrain),"radarHalfTurnControl":summary(wrong)}
    return {"centerEastNorth":coords[:2],"diameterKm":diameter,"probe":affines,**stats},(photo,terrain,half)


def valid_array(dataset,name):
    return dataset[name][0].filled(np.nan).astype(np.float32)


def fraction(mask,latitude):
    weights = np.cos(np.radians(latitude.astype(float)))
    return float(np.dot(mask.sum(axis=1),weights)/(weights.sum()*mask.shape[1]))


def cloud(cache, observation):
    file = f"uvi_{observation}_365_l3b_v21.nc"
    companion = file.replace("_l3b_","_l3bx_")
    with Dataset(cache/file) as m, Dataset(cache/companion) as src:
        lon = np.asarray(m["longitude"][:])
        lat = np.asarray(m["latitude"][:])
        require(np.allclose(lon,np.arange(2880)*.125+.0625,atol=2e-5,rtol=0)
                and np.allclose(lat,np.arange(1440)*.125-89.9375,atol=5e-6,rtol=0)
                and m["longitude"].units=="degrees_east" and m["latitude"].units=="degrees_north",
                "Unexpected cloud axis direction or seam")
        epoch = chartostring(m["DATE_OBS"][:]).item().strip("\0 ")
        require(epoch==chartostring(src["DATE_OBS"][:]).item().strip("\0 ")
                and np.array_equal(m["time"][:],src["time"][:]) and int(m["FIT_STAT"][0])==int(src["FIT_STAT"][0])==1
                and float(m["S_CLDALT"][0])==70 and chartostring(m["FILTER"][:]).item().strip("\0 ")=="365 nm",
                "Wrong cloud geometry or unconverged limb fit")
        radiance,inc,em = [valid_array(m,name) for name in ("radiance","inangle","emangle")]
        footprint = np.isfinite(radiance)
        usable = footprint & (radiance>0) & (inc<=85) & (em<=70)
        row,col = np.where(usable)
        sample = np.linspace(0,len(row)-1,min(len(row),20000),dtype=int)
        row,col = row[sample],col[sample]
        radiance_at_grid = radiance[row,col]
        ax = np.asarray(m["src_index_ax1"][0])[row,col].astype(int)
        ay = np.asarray(m["src_index_ax2"][0])[row,col].astype(int)
        original = valid_array(src,"radiance")
        glon = lon[col,None]
        glat = lat[row,None]
        def bracket(x,y):
            require(np.all(x>=0)&np.all(x<1024)&np.all(y>=0)&np.all(y<1024),"Companion index outside detector")
            candidates = original[y,x]
            eps = 128. # W m^-2 sr^-1 m^-1, much smaller than 365-nm dayside values
            return (radiance_at_grid>=np.min(candidates,axis=1)-eps)&(radiance_at_grid<=np.max(candidates,axis=1)+eps)
        zero_x = bracket(ax,ay-1)
        both_one = bracket(ax-1,ay-1)
        both_zero = bracket(ax,ay)
        old_lon = valid_array(src,"lon")[ay-1,ax]
        old_lat = valid_array(src,"lat")[ay-1,ax]
        dl = (old_lon-glon+180)%360-180
        distances = np.hypot(dl*np.cos(np.radians(glat)),old_lat-glat)
        predicted = np.degrees(np.arccos(np.clip(
            np.sin(np.radians(lat[row]))*math.sin(math.radians(float(m["S_SOLLAT"][0])))+
            np.cos(np.radians(lat[row]))*math.cos(math.radians(float(m["S_SOLLAT"][0])))*
            np.cos(np.radians(lon[col]-float(m["S_SOLLON"][0]))),-1,1)))
        incidence_error = np.abs(inc[row,col]-predicted)
        # Require most radiances to fall inside their four contributors and
        # distinguish that interpretation from the two native-index controls.
        passed = (zero_x.mean()>=.95 and zero_x.mean()-max(both_one.mean(),both_zero.mean())>=.05
                  and np.percentile(incidence_error,95)<.1)
        coords = {"subSolarEastNorth":[float(m[k][0]) for k in ("S_SOLLON","S_SOLLAT")],
                  "subSpacecraftEastNorth":[float(m[k][0]) for k in ("S_SSCLON","S_SSCLAT")]}
        output = {"file":file,"geometry":companion,"observationUtc":epoch+"Z","wavelengthNm":365,
                  "shape":[len(lat),len(lon)],"stepDegrees":.125,"cloudHeightAssumedKm":70,
                  "targetRadiusKmFromHeader":float(m["S_TGRADI"][0]),"limbFitStatus":int(m["FIT_STAT"][0]),
                  "mappedCells":int(footprint.sum()),"mappedFootprintAreaFraction":fraction(footprint,lat),
                  "screenedCells":int(usable.sum()),"screenedFootprintAreaFraction":fraction(usable,lat),
                  "geometryProbes":len(row),"radianceBracketPassFraction":float(zero_x.mean()),
                  "passesReviewCheck":bool(passed),
                  "bothOneBasedControlPassFraction":float(both_one.mean()),"bothZeroBasedControlPassFraction":float(both_zero.mean()),
                  "nearestSourceAngularDistanceP50P95MaxDeg":np.nanpercentile(np.nanmin(distances,axis=1),[50,95,100]).tolist(),
                  "incidenceAngleErrorP50P95MaxDeg":np.percentile(incidence_error,[50,95,100]).tolist(),**coords}
    return output, np.where(usable,radiance,np.nan), usable


def verify(cache, output):
    retrieved = checked_metadata(cache,json.loads((cache/"retrieval.json").read_bytes()))
    radar=tiff_grid(cache/C3,cache/"c3.lbl",retrieved[C3])
    dem=tiff_grid(cache/GTDR,cache/"gtdr.lbl",retrieved[GTDR])
    require(radar[2]["nodata"]==0 and dem[2]["nodata"]==-32768 and dem[2]["valueRange"]==[-2951,11687],
            "Unexpected radar/terrain values or missing-data convention")
    registration, panels = {}, {}
    for name in CRATERS:
        registration[name],panels[name] = compare_landmark(radar,dem,gazetteer(cache,name))
        registration[name]["gazetteer"] = SMALL[name+".html"]
    skies = [cloud(cache,observation) for observation in OBSERVATIONS]
    latitude = np.arange(1440)*.125-89.9375
    accepted = [s[2] for s in skies if s[0]["passesReviewCheck"]]
    require(accepted,"No cloud samples passed the project review check")
    combined = fraction(np.logical_or.reduce(accepted),latitude)
    report = {"status":"verified for globe-scale review","archiveFiles":retrieved,"reuse":terms(cache),
              "terrain":{"radarC3":radar[2],"elevationV02":dem[2],"landmarks":registration,
                         "sharedValidArea":shared_surface_coverage(radar,dem),
                         "nativeRadarFMAP":"Catalog and product label reviewed. USGS reports 92%, 75 m/px. Full native archive deferred."},
              "cloud":{"frames":[s[0] for s in skies],
                       "unionOfPassingScreenedAreaFractions":combined,
                       "geometryAcceptance":"At least 95% of sampled map radiances fall within the four source values, at least five percentage points above both alternate index conventions, and 95th-percentile solar-incidence agreement is better than 0.1 degrees.",
                       "displayMask":"Finite positive radiance, solar incidence <=85 degrees and emission <=70 degrees. An inspection screen chosen for this review.",
                       "gridNote":"East-positive 0–360 longitude and increasing latitude. Rotate longitude and flip latitude order for a north-up −180–180 asset.",
                       "companionIndexNote":"In the tested v21 files the X indices directly address NumPy columns, while Y requires subtracting one. Tested against the ordinary both-one-based and both-zero-based interpretations. This is a product-local observation."},
              "limitations":["Clouds evolve and remain on a separate atmospheric shell. Combined coverage spans different observation times.",
                             "Radar brightness records backscatter, with incidence, roughness and material effects; fine radar features are not independently recovered by the coarser altimetry.",
                             "The detached labels and GeoTIFF transforms agree. Named landmarks provide local checks, not surveyed subpixel alignment."]}
    output.mkdir(parents=True,exist_ok=True)
    write_json(output/"phase7-venus-source-results.json",report)
    return report,radar,dem,panels,skies


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    report,*_ = verify(args.cache,args.output)
    print(json.dumps({"coverage":{k:v["approxAreaFraction"] for k,v in report["terrain"].items() if isinstance(v,dict) and "approxAreaFraction" in v},
                      "cloud":[(f["observationUtc"],f["screenedFootprintAreaFraction"]) for f in report["cloud"]["frames"]]}))
