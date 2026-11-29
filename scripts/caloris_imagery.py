"""Acquire and replay calibrated MESSENGER image windows from four archived PDS tiles.

Run with Python, NumPy, and requests. Supply a local cache directory and a numeric
JSON output. Pass --fetch to allow public-archive downloads on cache misses.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import threading
import time
import xml.etree.ElementTree as ET

import numpy as np
import requests


WINDOWS = {"rim": (171, 179, 40, 48), "interior": (167, 175, 28, 36)}
PPD = 256
PDS = "https://d29bxnxiw0kjau.cloudfront.net"
VOLUMES = {"BDR": "4001", "LOI": "7201"}
MD5 = {"BDR-NE": "9591e55f837dc37e5399791ccf8ed4c5",
       "BDR-SE": "33517dd69f46c52f3aaf35db870200a3",
       "LOI-NE": "6479ea0034bf6b4d6561d2e230a23a2c",
       "LOI-SE": "b7f6265b93b2371e7c9531f44123d487"}
HTTP = threading.local()


def client():
    if not hasattr(HTTP, "session"):
        HTTP.session = requests.Session()
        HTTP.session.headers["User-Agent"] = "Galaxy-Map-Caloris-Source-Check/1.0"
    return HTTP.session


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def cached(path, fetch, download):
    if path.is_file():
        return path.read_bytes()
    if not fetch:
        raise FileNotFoundError(path)
    for attempt in range(4):
        try:
            data = download()
            temporary = path.with_suffix(path.suffix + ".part")
            temporary.write_bytes(data)
            temporary.replace(path)
            return data
        except (requests.RequestException, OSError) as error:
            if attempt == 3:
                raise
            print(f"Retry {attempt+1} for {path.name}: {type(error).__name__}", flush=True)
            time.sleep(2 ** attempt)


def metadata(url):
    response = client().get(url, timeout=(20, 45))
    response.raise_for_status()
    return response.content


class Tile:
    def __init__(self, product, quadrant, directory, fetch):
        self.directory = directory
        self.fetch = fetch
        self.product = product
        self.quadrant = quadrant
        self.name = f"MDIS_{product}_256PPD_H04{quadrant}2"
        self.url = f"{PDS}/MSGRMDS_{VOLUMES[product]}/{product}/H04/{self.name}.IMG"
        self.label_url = self.url[:-3] + "xml"
        pds3_url = self.url[:-3] + "LBL"
        old = cached(directory/(self.name + ".LBL"), fetch, lambda: metadata(pds3_url))
        new = cached(directory/(self.name + ".XML"), fetch, lambda: metadata(self.label_url))
        pds3 = old.decode("ascii")
        xml = ET.fromstring(new)
        self.fields = {leaf.tag.split("}")[-1]: (leaf.text or "").strip() for leaf in xml.iter()}
        def value(key):
            return re.search(r"^\s*" + re.escape(key) + r"\s*=\s*(.+)$", pds3, re.M)[1].strip().split()[0].strip('"')
        def numeric(key):
            return float(value(key))
        self.lines = int(value("LINES"))
        self.samples = int(value("LINE_SAMPLES"))
        self.size = self.samples*self.lines*6*4
        self.md5 = MD5[f"{product}-{quadrant}"]
        file_node = next(node for node in xml.findall(".//{*}File")
                         if node.findtext("{*}file_name","").upper() == self.name + ".IMG")
        require(file_node.findtext("{*}md5_checksum") == self.md5
                and int(file_node.findtext("{*}file_size")) == self.size, self.name + " archive identity")
        require(value("PRODUCT_ID") == self.name and value("DATA_SET_ID") == f"MESS-H-MDIS-5-RDR-{product}-V1.0"
                and value("SAMPLE_TYPE") == "PC_REAL" and value("SAMPLE_BITS") == "32"
                and value("BAND_STORAGE_TYPE") == "BAND_SEQUENTIAL" and value("BANDS") == "6"
                and '"REFLECTANCE 750NM"' in pds3 and '"SOLAR INCIDENCE ANGLE"' in pds3
                and value("POSITIVE_LONGITUDE_DIRECTION") == "EAST"
                and value("COORDINATE_SYSTEM_NAME") == "PLANETOCENTRIC", self.name + " layout")
        self.radius = numeric("A_AXIS_RADIUS")*1000
        require(self.radius == 2439400 and numeric("C_AXIS_RADIUS")*1000 == self.radius, "Mercury sphere")
        self.stdpar = float(self.fields["standard_parallel_1"])
        self.lon0 = float(self.fields["longitude_of_central_meridian"])
        self.metres_x = math.pi/180*self.radius*math.cos(math.radians(self.stdpar))
        self.metres_y = math.pi/180*self.radius
        label_scale = float(self.fields["pixel_resolution_x"])
        require(label_scale == float(self.fields["pixel_resolution_y"]) == numeric("MAP_SCALE")
                and self.lon0 == numeric("CENTER_LONGITUDE") and self.stdpar == numeric("CENTER_LATITUDE"),
                "PDS3/PDS4 scale, standard parallel or origin disagree")
        corner_x = float(self.fields["upperleft_corner_x"])
        corner_y = float(self.fields["upperleft_corner_y"])
        require(abs(corner_y/label_scale-(numeric("LINE_PROJECTION_OFFSET")+.5)) < 1e-6
                and abs(corner_x/label_scale-(-numeric("SAMPLE_PROJECTION_OFFSET")-.5)) < 1e-6,
                self.name + " label offset conversion mismatch")
        browse_url = f"{PDS}/MSGRMDS_{VOLUMES[product]}/EXTRAS/BROWSE/H04/{self.name}.PNG"
        browse_aux_url = browse_url + ".aux.xml"
        aux = cached(directory/(self.name+".PNG.AUX.XML"), fetch, lambda: metadata(browse_aux_url))
        def png_ihdr():
            with client().get(browse_url,headers={"Range":"bytes=0-32"},stream=True,timeout=(20,45)) as r:
                r.raise_for_status()
                require(r.status_code==206 and r.headers["content-range"].startswith("bytes 0-32/"),"Expected PNG IHDR range")
                return r.content
        png = cached(directory/(self.name+".PNG.IHDR"), fetch, png_ihdr)
        require(len(png)==33 and png[:8]==bytes.fromhex("89504e470d0a1a0a") and png[12:16]==b"IHDR"
                and struct.unpack(">II",png[16:24])==(self.samples,self.lines), "Browse vs science grid mismatch")
        gt = [float(n) for n in ET.fromstring(aux).findtext("GeoTransform").split(",")]
        require(gt[2]==gt[4]==0 and gt[1]==-gt[5] and abs(gt[1]-label_scale)<1e-5,"Browse vs science pixel spacing mismatch")
        self.scale = gt[1]
        self.west = self.lon0 + gt[0]/self.metres_x
        self.north = gt[3]/self.metres_y
        self.dx = self.scale/self.metres_x
        self.dy = self.scale/self.metres_y
        require(abs(self.west-numeric("WESTERNMOST_LONGITUDE"))<1e-6 and
                abs(self.north-numeric("MAXIMUM_LATITUDE"))<1e-6, "Producer edge does not match archived extent")
        origin_delta=[(corner_x-gt[0])/self.scale,(corner_y-gt[3])/self.scale]
        require(abs(origin_delta[0]+1)<.0001 and abs(origin_delta[1]-1)<.0001,"Unexpected PDS4 vs producer grid")
        # The mission MAP.CAT defines 1-based integer sample/line centers.
        # Its center formula gives corner (-sampleOffset,+lineOffset)*scale.
        mission_delta=[(-numeric("SAMPLE_PROJECTION_OFFSET")*label_scale-gt[0])/self.scale,
                       (numeric("LINE_PROJECTION_OFFSET")*label_scale-gt[3])/self.scale]
        require(abs(mission_delta[0]+.5)<.0001 and abs(mission_delta[1]-.5)<.0001,"Unexpected label center convention")
        self.info = {"productId":self.name, "imgUrl":self.url, "pds3LabelUrl":pds3_url,
            "odeProductIndexUrl":f"https://oderest.rsl.wustl.edu/live2/?query=product&results=fp&target=mercury&productid={self.name}&output=json",
            "pds4LabelUrl":self.label_url, "pds3LabelSha256":sha(old), "pds4LabelSha256":sha(new),
            "lidvid":xml.findtext("./{*}Identification_Area/{*}logical_identifier") + "::" +
                     xml.findtext("./{*}Identification_Area/{*}version_id"),
            "archiveBytes":self.size, "archiveDeclaredMd5AndObservedETag":self.md5,
            "sourceShapeLinesSamples":[self.lines,self.samples], "radiusM":self.radius,
            "projection":"Equirectangular, planetocentric, positive east, north up",
            "standardParallel":self.stdpar, "centralMeridian":self.lon0, "nativePixelSpacingM":self.scale,
            "producerTransformUrl":browse_aux_url, "producerTransformSha256":sha(aux),"producerTransform":gt,
            "browsePngUrl":browse_url,"browseIHDR33ByteSha256":sha(png),"browseGridMatchesScienceDimensions":True,
            "pds4UpperLeftXYMetres":[corner_x,corner_y], "outerWestDeg":self.west, "outerNorthDeg":self.north,
            "nativeEastStepDeg":self.dx, "nativeSouthStepDeg":self.dy,
            "labelWestNorthDeg":[numeric("WESTERNMOST_LONGITUDE"), numeric("MAXIMUM_LATITUDE")],
            "pds4MinusProducerInNativePixelWidthsEastNorth":origin_delta,
            "missionFormulaMinusProducerInNativePixelWidthsEastNorth":mission_delta,
            "missionMapCatalogUrl":f"{PDS}/MSGRMDS_{VOLUMES[product]}/CATALOG/{product}_MAP.CAT",
            "declaredMissingConstant":self.fields.get("missing_constant")}

    def exact_range(self, first, last):
        name = f"{self.md5}-{first}-{last}"
        file = self.directory/"ranges"/(name+".bin")
        manifest = file.with_suffix(".sha256")
        def download():
            header = {"Range":f"bytes={first}-{last}", "If-Match":f'"{self.md5}"', "Accept-Encoding":"identity"}
            with client().get(self.url, headers=header, stream=True, timeout=(25, 80)) as r:
                r.raise_for_status()
                require(r.status_code == 206 and r.headers.get("Content-Range") == f"bytes {first}-{last}/{self.size}"
                        and r.headers.get("ETag",'').strip('"') == self.md5, "Unexpected range or archive version")
                payload = r.content
            require(len(payload) == last-first+1, "Incomplete range")
            manifest.write_text(sha(payload) + "\n", encoding="ascii")
            return payload
        data = cached(file, self.fetch, download)
        require(len(data) == last-first+1 and sha(data)==manifest.read_text().strip(), "Changed local range "+name)
        return data, {"start":first,"stopInclusive":last,"bytes":len(data),"sha256":sha(data)}

    def read_range(self, first, last):
        """Reuse verified partial responses even when rectified boundaries move by a pixel."""
        candidates=[]
        for file in (self.directory/"ranges").glob(self.md5+"-*.bin"):
            _,lo,hi=file.stem.split("-")
            lo,hi=int(lo),int(hi)
            if lo<=last and hi>=first:
                candidates.append((lo,hi))
        chunks=[]
        sources=[]
        offset=first
        for lo,hi in sorted(candidates):
            if hi<offset:
                continue
            if lo>offset:
                data,src=self.exact_range(offset,lo-1)
                chunks.append(data)
                sources.append(src)
                offset=lo
            data,src=self.exact_range(lo,hi)
            stop=min(hi+1,last+1)
            chunks.append(data[offset-lo:stop-lo])
            sources.append(src)
            offset=stop
            if offset>last:
                break
        if offset<=last:
            data,src=self.exact_range(offset,last)
            chunks.append(data)
            sources.append(src)
        combined=b"".join(chunks)
        require(len(combined)==last-first+1,"Range assembly failed")
        rec={"start":first,"stopInclusive":last,"bytes":len(combined),"sha256":sha(combined)}
        if len(sources)!=1 or sources[0]!=rec:
            rec["sourceRanges"]=sources
        return combined,rec

    def tile_window(self, lats, lons, step_rows=96):
        row = np.rint((self.north-lats)/self.dy-.5).astype(int)
        require(np.max(np.abs(row-((self.north-lats)/self.dy-.5))) < .0001
                and np.all(np.diff(row)==1), "Latitude grid mismatch")
        col = (lons-self.west)/self.dx-.5
        left = np.floor(col).astype(int)
        weight = col-left
        require(0 <= row[0] <= row[-1] < self.lines and 0 <= left.min() and left.max()+1 < self.samples, "Window outside tile")
        def part(pair):
            a,b=pair
            first = 4*(row[a]*self.samples+left.min())
            last = 4*(row[b-1]*self.samples+left.max()+2)-1
            data, rec = self.read_range(int(first),int(last))
            native = np.ndarray((b-a,left.max()-left.min()+2), dtype="<f4", buffer=data,
                                strides=(self.samples*4,4))
            # BDR declares a large negative sentinel. LOI does not declare a
            # missing value in these labels; isolate nonphysical negative I/F as well.
            valid = np.isfinite(native) & (native>=0)
            src_col = left-left.min()
            ok = valid[:,src_col] & valid[:,src_col+1]
            values = np.where(ok, native[:,src_col]* (1-weight) + native[:,src_col+1]*weight,np.nan).astype("<f4")
            return values, rec, int((~valid).sum())
        chunks=[(a,min(a+step_rows,len(row))) for a in range(0,len(row),step_rows)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            parts=list(pool.map(part,chunks))
        return np.concatenate([p[0] for p in parts]), {
            "productId":self.name, "zeroBasedNativeRowRange":[int(row[0]),int(row[-1])],
            "zeroBasedNativeColRange":[int(left.min()),int(left.max()+1)],
            "nativeInvalidSamples":sum(p[2] for p in parts), "ranges":[p[1] for p in parts]}

    def incidence_sample(self, lat, lon):
        row=round((self.north-lat)/self.dy-.5)
        col=round((lon-self.west)/self.dx-.5)
        start=4*((3*self.lines+row)*self.samples+col)
        data, receipt=self.read_range(start,start+3)
        angle=float(np.frombuffer(data,dtype="<f4")[0])
        require(0<=angle<=180,"Invalid solar incidence sample")
        return {"requestedLatLon":[lat,lon], "sampleCenterLatLon":[self.north-(row+.5)*self.dy,self.west+(col+.5)*self.dx],
                "incidenceAngleDegrees":angle, "productId":self.name,"range":receipt}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("receipt",type=Path)
    parser.add_argument("--fetch",action="store_true")
    args=parser.parse_args()
    (args.directory/"ranges").mkdir(exist_ok=True,parents=True)
    result={"method":"Full-dimension producer GDAL sidecar upper-left Cartesian pixel edge, cross-checked against PDS3 geographic bounds; north-up 256 samples/degree geographic cell centers. Native rows coincide. Linear interpolation in longitude between valid source samples; NaN if either is nonfinite or negative. Coordinates planetocentric and east-positive.",
            "originDiscrepancy":"For these four products, the migrated PDS4 cartographic upper-left corner is about one native cell west and north of the producer browse geotransform. The archived mission center formula falls halfway between these conventions. The producer transform matches both full-size matrix dimensions and the geographic edges in the PDS3 label. The adopted origin is recorded per native tile. The span is about 235 m diagonally in the projected grid; carry this as a systematic registration ambiguity.",
            "productCaveat":"The LOI PDS4 primary result and IDs identify low-incidence observations; its file-area description repeats a generic BDR 74-degree paragraph. Use actual band-four samples for these windows. LOI science labels omit a missing constant; nonfinite and negative I/F samples are masked for these previews.",
            "radiometry":"Photometrically normalized monochrome MESSENGER MDIS 750 nm I/F in dimensionless units, not RGB or pure unshaded albedo. Nominal normalization geometry i=30, e=0, g=30 degrees.",
            "integrity":"Each HTTP 206 range is bound to the binary length and ETag matching its PDS4 label MD5. Retained ranges have independent SHA-256 checks. Reusing partial caches can change the transport segment boundaries; the requested science spans and output pixel hashes are invariant. Full tile MD5 is archive-declared and was not recomputed locally.",
            "products":[], "windows":{}, "incidenceInterpretation":"Band 4 sampled at four points per product per region; observed incidence summaries describe only these samples."}
    for product in VOLUMES:
        tiles={q:Tile(product,q,args.directory,args.fetch) for q in ("NE","SE")}
        result["products"].extend(tile.info for tile in tiles.values())
        for window,(west,east,south,north) in WINDOWS.items():
            lat=north-(np.arange((north-south)*PPD)+.5)/PPD
            lon=west+(np.arange((east-west)*PPD)+.5)/PPD
            mosaic=np.full((len(lat),len(lon)),np.nan,dtype="<f4")
            pieces=[]
            for q,tile in tiles.items():
                owned=(lat>=43.75) if q=="NE" else (lat<43.75)
                if np.any(owned):
                    mosaic[owned],record=tile.tile_window(lat[owned],lon)
                    pieces.append(record)
            out=args.directory/f"{product.lower()}-{window}.npy"
            temporary = out.with_suffix(".npy.part")
            with temporary.open("wb") as stream:
                np.save(stream, mosaic, allow_pickle=False)
            temporary.replace(out)
            print(out,flush=True)
            samples = []
            for y in (north-2,south+2):
                for x in (west+2,east-2):
                    samples.append(tiles["NE" if y>=43.75 else "SE"].incidence_sample(y,x))
            finite=mosaic[np.isfinite(mosaic)]
            require(finite.size > mosaic.size*.5 and np.ptp(finite)>0, "Insufficient usable contrast")
            info=result["windows"].setdefault(window,{"boundsWestEastSouthNorth":[west,east,south,north],
                    "pixelsPerDegree":PPD,"firstCenterLatLon":[float(lat[0]),float(lon[0])],"shape":list(mosaic.shape)})
            info[product]={"array":out.name,"npySha256":sha(out.read_bytes()), "finitePixels":int(finite.size),
                "missingPixels":int(mosaic.size-finite.size),"ifPercentiles_0_5_50_95_100":np.percentile(finite,[0,5,50,95,100]).tolist(),
                "nativeTiles":pieces,"incidenceSamples":samples}
    result["scheduledReflectanceSpanBytes"]=sum(
        rec["bytes"] for window in result["windows"].values() for product in VOLUMES
        for tile in window[product]["nativeTiles"] for rec in tile["ranges"])
    result["scheduledIncidencePointBytes"]=sum(
        sample["range"]["bytes"] for window in result["windows"].values()
        for product in VOLUMES for sample in window[product]["incidenceSamples"])
    result["fullNativeTileBytesRepresentedByLabels"]=sum(tile["archiveBytes"] for tile in result["products"])
    result["status"]="passed"
    args.receipt.parent.mkdir(parents=True,exist_ok=True)
    temporary = args.receipt.with_suffix(".json.part")
    temporary.write_bytes(json_bytes(result))
    temporary.replace(args.receipt)


if __name__=="__main__":
    main()
