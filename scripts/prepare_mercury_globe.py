"""Prepare offline image and terrain derivatives from the verified USGS archives."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib

import numpy as np

from caloris_elevation import HEADER_LENGTH, grid_info, require, tiff_tags
from check_caloris_mosaic_origin import FILES, HEAD, grid as imagery_grid
from fetch_mercury_globe import SOURCES, digest, save_json

DOCS = Path(__file__).resolve().parents[1] / "docs"


def read_header(path, size):
    with path.open("rb") as stream:
        return stream.read(size)


def open_grids(directory):
    receipt = json.loads((directory / "mercury-globe-download.json").read_bytes())
    for key, (name, size, etag) in SOURCES.items():
        stamp = receipt[key]
        require(stamp["file"] == name and stamp["verifiedMultipartETag"] == etag,
                f"Wrong archive recorded for {key}")
        path = directory / name
        require(path.stat().st_size == size and digest(path) == stamp["sha256"],
                f"Archive check failed for {key}")
    photo = directory / SOURCES["loi"][0]
    header = read_header(photo, HEAD)
    require(sha256(header).hexdigest() == FILES["LOI"][2], "Unexpected LOI header")
    strips, west, north, spacing = imagery_grid(header)
    require(all(b-a == 92160 for a,b in zip(strips,strips[1:])), "Noncontiguous LOI strips")
    pixels = np.memmap(photo, "u1", mode="r", offset=strips[0], shape=(46080,92160))
    terrain = directory / SOURCES["dem"][0]
    tags = tiff_tags(read_header(terrain, HEADER_LENGTH))
    frame = grid_info(tags)
    require(abs(west+180)<1e-8 and abs(north-90)<1e-8 and abs(spacing*256-1)<1e-8
            and abs(frame["westernEdgeDeg"])<1e-8 and abs(frame["northernEdgeDeg"]-90)<1e-8
            and abs(frame["degreePerPixel"]*64-1)<1e-8, "Unexpected source grid")
    heights = np.memmap(terrain, "<i2", mode="r", offset=tags[273][0], shape=(11520,23040))
    return pixels, heights, receipt


def block_totals(source, width, nodata):
    src_rows, src_cols = source.shape
    height = width//2
    x = np.arange(width+1, dtype=np.int64)*src_cols//width
    y = np.arange(height+1, dtype=np.int64)*src_rows//height
    totals = np.empty((height,width), dtype=np.int32)
    counts = np.empty(totals.shape, dtype=np.uint16)
    for i, (start, end) in enumerate(zip(y,y[1:])):
        rows = source[start:end]
        valid = rows != nodata
        counts[i] = np.add.reduceat(valid.sum(axis=0,dtype=np.uint16), x[:-1], dtype=np.uint16)
        summed = np.sum(rows, axis=0, where=valid, dtype=np.int32)
        totals[i] = np.add.reduceat(summed, x[:-1])
    return totals, counts, np.outer(np.diff(y),np.diff(x)).astype(np.uint16)


def half(array):
    rows, cols = array.shape
    return array.reshape(rows//2,2,cols//2,2).sum(axis=(1,3), dtype=np.int32)


def png(path, samples):
    height, width = samples.shape
    def chunk(kind, data):
        return struct.pack(">I",len(data)) + kind + data + struct.pack(">I",zlib.crc32(kind+data))
    writer = zlib.compressobj(4)
    with path.open("wb") as stream:
        stream.write(b"\x89PNG\r\n\x1a\n")
        stream.write(chunk(b"IHDR",struct.pack(">2I5B",width,height,8,0,0,0,0)))
        for row in samples.astype(np.uint8,copy=False):
            if data := writer.compress(b"\x00"+row.tobytes()):
                stream.write(chunk(b"IDAT",data))
        stream.write(chunk(b"IDAT",writer.flush()))
        stream.write(chunk(b"IEND",b""))


def sample_controls(pixels, heights, cache):
    cal = cache / "caloris"
    reference = json.loads((DOCS/"phase7-caloris-mosaic-origin.json").read_bytes())["rows"]["LOI"]
    photo_points = 0
    shifted_rows = 0
    for name, lines in reference.items():
        for line in lines:
            row = round((90-line["latitudeNorth"])*256-.5)
            col = round((line["firstCenterLongitudeEast"]+180)*256-.5)
            data = pixels[row,col:col+line["globalBytes"]]
            require(sha256(data.tobytes()).hexdigest() == line["globalRowSha256"], f"LOI reference differs in {name}")
            wrong = pixels[row,(col+46080)%92160:((col+46080)%92160)+data.size]
            shifted_rows += not np.array_equal(data,wrong)
            photo_points += data.size
    require(shifted_rows == 16, "Half-turn control did not give different imagery")

    cal_bounds = {"rim":(171,179,40,48),"interior":(167,175,28,36)}
    for key,(west,east,south,north) in cal_bounds.items():
        expected = np.load(cal/"dem"/f"east-{key}-elevation.npy", allow_pickle=False)
        actual = heights[(90-north)*64:(90-south)*64,west*64:east*64]
        require(np.array_equal(actual.astype(np.float32)*.5,expected),
                f"Full archive has a geographic displacement in {key}")
    align = json.loads((DOCS/"phase7-caloris-alignment.json").read_bytes())
    lon, lat = align["namedCraterContext"]["centerEastNorthDeg"]
    ailey = float(heights[int((90-lat)*64),int(lon*64)])*.5
    require(ailey == -916, "Ailey elevation differs from regional verification")
    return {"loiReferenceRows":16,"loiReferenceSamples":photo_points,"halfTurnRowsRejected":shifted_rows,
            "terrainReferenceSamples":2*512**2,"aileyEastNorth":[lon,lat],"aileyCenterMeters":ailey}


def write_derivatives(directory, output, cache):
    output.mkdir(parents=True,exist_ok=True)
    photo, terrain, source = open_grids(directory)
    checks = sample_controls(photo,terrain,cache)
    totals, counts, areas = block_totals(photo,8192,0)
    variants = {}
    for width in (8192,4096):
        if width == 4096:
            totals, counts, areas = half(totals), half(counts), half(areas)
        brightness = np.full(counts.shape, 32, dtype=np.float32)
        np.divide(totals, counts, where=counts>0, out=brightness)
        image, coverage = output/f"loi-{width}.png",output/f"loi-coverage-{width}.png"
        png(image,np.rint(brightness))
        fraction = np.rint(255*counts.astype(np.float32)/areas)
        png(coverage,np.maximum(fraction,counts>0))
        variants[str(width)] = {"image":image.name,"imageSha256":digest(image),"coverage":coverage.name,
                                "coverageSha256":digest(coverage),"validSourceFraction":int(counts.sum())/int(areas.sum()),
                                "allMissingCells":int(np.count_nonzero(counts==0))}

    totals, counts, areas = block_totals(terrain,2048,-32768)
    # Columns begin at 0°E in V02. Move 180°E to the beginning of the common grid.
    metres = np.roll(np.divide(totals*.5,counts,where=counts>0,out=np.full(totals.shape,np.nan)),1024,axis=1)
    known = np.roll(counts.astype(np.float32)/areas,1024,axis=1)
    np.save(output/"terrain-meters.npy",metres.astype(np.float32),allow_pickle=False)
    np.save(output/"terrain-coverage.npy",known.astype(np.float32),allow_pickle=False)
    checks["poleCoverageFractions"] = {"north":float(known[0].mean()),"south":float(known[-1].mean())}
    # Both sides of the map seam are 180° in the source V02 frame.
    require(np.allclose(metres[:,0],np.divide(totals[:,1024]*.5,counts[:,1024],where=counts[:,1024]>0,
                        out=np.full(metres.shape[0],np.nan)),equal_nan=True), "East seam grid differs")
    require(np.allclose(metres[:,-1],np.divide(totals[:,1023]*.5,counts[:,1023],where=counts[:,1023]>0,
                        out=np.full(metres.shape[0],np.nan)),equal_nan=True), "West seam grid differs")
    save_json(output/"derivatives.json",{"sources":source,"textures":variants,
              "terrain":{"meters":"terrain-meters.npy","metersSha256":digest(output/"terrain-meters.npy"),
                         "coverage":"terrain-coverage.npy","coverageSha256":digest(output/"terrain-coverage.npy"),
                         "shape":[1024,2048],"missingCells":int(np.count_nonzero(~np.isfinite(metres))),
                         "rangeMeters":[float(np.nanmin(metres)),float(np.nanmax(metres))]},
              "commonGrid":{"westEdgeEastDeg":-180,"northEdgeDeg":90,"radiusKm":2439.4,
                            "basis":"Planetocentric, east-positive; row 0 north, pixel centers"},
              "method":"Source-cell means in longitude/latitude blocks. Zero LOI and -32768 DEM are masked. Output image coverage is retained as fraction of available source cells.",
              "checks":checks})
    print(json.dumps(checks),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mercury",type=Path,help="Source cache containing globe/ and caloris/")
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    write_derivatives(args.mercury/"globe",args.output,args.mercury)
