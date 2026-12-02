"""Build both moon surfaces from the NASA PDS V2.0 archive and the USGS Viking mosaic."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
from zipfile import ZipFile

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[1]
PDS_HASH = "384a22cdbe62cd446380eb1ff25cab13e9e87d6291ae18831bf8e79301f07579"
VIKING_HASH = "d7934d5b209e5f31ed26297e1e85a4713d8d0aa2906111ffe4b3d60d02ae0ccb"
PDS_LICENSE = "https://data.nasa.gov/dataset/small-body-shape-models-v2-0-36868"
USGS_LICENSE = "https://astrogeology.usgs.gov/search/map/phobos_viking_global_mosaic_5m"


def grid_shape(table, step):
    records = np.loadtxt(BytesIO(table))
    latitudes = np.arange(-90, 91, step)
    west = np.arange(0, 361, step)
    grid = records.reshape(len(latitudes), len(west), 3)
    seam_delta = np.max(np.abs(grid[:,0,2]-grid[:,-1,2]))
    if not (np.all(grid[:,:,0] == latitudes[:,None]) and np.all(grid[:,:,1] == west)
            and seam_delta <= .023 and np.isfinite(grid).all() and np.all(grid[:,:,2]>0)):
        raise ValueError("The radius table does not match its published coordinate grid")
    # Reverse west-positive longitudes to form an east-positive ring starting at 0.
    radii = grid[:,::-1,2][:,:-1].copy()
    # The source Phobos endpoints differ by up to 22.7 m. Average at the
    # shared meridian to keep the mesh closed without choosing either endpoint.
    radii[:,0] = (grid[:,0,2]+grid[:,-1,2])/2
    lon = np.radians(west[:-1])[None,:]
    lat = np.radians(latitudes[1:-1])[:,None]
    coslat = np.cos(lat)
    radius = radii[1:-1]
    positions = np.stack((radius*coslat*np.cos(lon), radius*np.sin(lat),
                          -radius*coslat*np.sin(lon)),axis=-1)
    points = np.vstack((positions.reshape(-1,3),[0,radii[0,0],0],[0,radii[-1,0],0]))
    count = len(lon.ravel())
    rows = np.arange(positions.shape[0]*count).reshape(-1,count)
    next_col = np.roll(rows,-1,axis=1)
    south, north = len(points)-2, len(points)-1
    faces = np.concatenate((
        np.stack((rows[:-1],next_col[:-1],rows[1:]),axis=-1).reshape(-1,3),
        np.stack((next_col[:-1],next_col[1:],rows[1:]),axis=-1).reshape(-1,3),
        np.column_stack((np.full(count,south),next_col[0],rows[0])),
        np.column_stack((np.full(count,north),rows[-1],next_col[-1])),
    ))
    return points, faces


def subdivide(points, faces):
    # Split shared triangle edges at their midpoints. This retains the source
    # surface while giving the camera mosaic more facets to sample.
    edges = np.sort(faces[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
    unique, remap = np.unique(edges,axis=0,return_inverse=True)
    ab, bc, ca = (remap.reshape(-1,3)+len(points)).T
    a,b,c = faces.T
    points = np.vstack((points,points[unique].mean(axis=1)))
    faces = np.column_stack((a,ab,ca,ab,b,bc,ca,bc,c,ab,bc,ca)).reshape(-1,3)
    return points,faces


def orientations(points, faces):
    origin = points[faces]
    cross = np.cross(origin[:,1]-origin[:,0],origin[:,2]-origin[:,0])
    inward = (cross*origin.mean(axis=1)).sum(axis=1) < 0
    faces[inward] = faces[inward][:,[0,2,1]]
    cross[inward] *= -1
    normals = np.zeros_like(points)
    for index in range(3):
        np.add.at(normals,faces[:,index],cross)
    normals /= np.linalg.norm(normals,axis=1,keepdims=True)
    return normals,np.linalg.norm(cross,axis=1)


def sample(mosaic, points, faces, area):
    x,y,z = points[faces].mean(axis=1).T
    lon = np.degrees(np.arctan2(-z,x))
    lat = np.degrees(np.arctan2(y,np.hypot(x,z)))
    height,width = mosaic.shape
    row = np.minimum(((90-lat)*height/180).astype(int),height-1)
    col = ((lon+180)*width/360).astype(int)%width
    dn = mosaic[row,col].astype(float)
    observed = dn>0
    low,high = np.percentile(dn[observed],[2,98])
    values = .065+.305*np.clip((dn-low)/(high-low),0,1)
    values[~observed] = -1
    return values.astype("<f4"),int(observed.sum()),float(area[observed].sum()/area.sum())


def build(archive_path, viking_path):
    if sha256(archive_path.read_bytes()).hexdigest()!=PDS_HASH or sha256(viking_path.read_bytes()).hexdigest()!=VIKING_HASH:
        raise ValueError("Source files differ from the license and alignment review")
    output = ROOT/"assets/martian-moons"
    output.mkdir(parents=True,exist_ok=True)
    with ZipFile(archive_path) as archive, rasterio.open(viking_path) as raster:
        if (raster.width,raster.height)!=(14400,7200):
            raise ValueError("Unexpected Viking grid")
        for name,step,splits in (("phobos",2,1),("deimos",5,2)):
            table = archive.read(f"data/{name}.tab")
            points,faces = grid_shape(table,step)
            for _ in range(splits):
                points,faces = subdivide(points,faces)
            points = points.astype("<f4")
            faces = faces.astype("<u4")
            normals,area = orientations(points.astype(float),faces)
            edges = np.sort(faces[:,[0,1,1,2,2,0]].reshape(-1,2),axis=1)
            _,edge_counts = np.unique(edges,axis=0,return_counts=True)
            assert np.all(edge_counts==2) and np.all(area>0)
            if name=="phobos":
                mosaic = raster.read(1,out_shape=(1800,3600))
                image_source = {"label":"Phil Stooke / USGS Viking mosaic","url":USGS_LICENSE,"sha256":VIKING_HASH}
            else:
                fits = archive.read("data/deimosm.fit")
                mosaic = np.frombuffer(fits,dtype=np.uint8,count=1440*720,offset=2880).reshape(720,1440)
                image_source = {"label":"Thomas et al. / NASA PDS Viking mosaic","url":PDS_LICENSE,"sha256":sha256(fits).hexdigest()}
            pixels,count,coverage = sample(mosaic,points,faces,area)
            radius = np.linalg.norm(points.astype(float),axis=1)
            packed_normals = np.rint(normals*32767).astype("<i2").tobytes()
            header = struct.pack("<8sII",b"GMMSRF01",len(points),len(faces))
            before_indices = header+points.tobytes()+packed_normals
            binary = before_indices+bytes((-len(before_indices))%4)+faces.tobytes()+pixels.tobytes()
            (output/f"{name}.surface").write_bytes(binary)
            path = ROOT/f"data/martian-moons/{name}.json"
            previous = json.loads(path.read_bytes())
            previous.pop("review",None)
            previous.pop("reflectance",None)
            previous["geometry"].update(outerRadiusKm=float(radius.max()),minimumRadiusKm=float(radius.min()),
                                       axisExtentsKm=np.ptp(points.astype(float),axis=0)[[0,2,1]].tolist())
            previous["asset"] = {"format":"GMMSRF01","bytes":len(binary),"sha256":sha256(binary).hexdigest(),
                                 "vertices":len(points),"triangles":len(faces),"reportedFaces":count}
            previous["imagery"] = {"reportedAreaFraction":coverage,"missingFillLinear":.18}
            previous["shapeProduct"] = f"Thomas et al. · {name}.tab · {step}° radius grid"
            previous["sources"] = [{"label":"Thomas et al. / NASA PDS V2.0 shape","url":PDS_LICENSE,"sha256":sha256(table).hexdigest()},
                                   image_source]
            previous["processingNote"] = ("Viking mosaic brightness is contrast-stretched for display. "
                                          "Light gray fills areas without mapped imagery. The historical Sun and inspection controls use the saved epoch.")
            previous["sourceArchive"] = {"identifier":"EAR-A-5-DDR-SHAPE-MODELS-V2.0",
                                         "sha256":PDS_HASH,"reuse":"U.S. public domain"}
            path.write_text(json.dumps(previous,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
            print(name,len(faces),round(coverage*100,2),sha256(binary).hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("viking",type=Path)
    args = parser.parse_args()
    build(args.archive,args.viking)
