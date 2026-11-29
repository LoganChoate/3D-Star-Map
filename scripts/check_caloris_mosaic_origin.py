"""Compare calibrated MDIS source rows with a separate georeferenced USGS 8-bit mosaic."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import struct

import numpy as np

from caloris_elevation import download, require
from caloris_imagery import Tile
from check_caloris_alignment import WINDOWS, digest


HEAD = 750000
FILES = {
    "BDR": (4247470901, '"a4cd0c5c563f0580176483c08a97af3b-507"',
            "16382631ad035383ba5aef70f7de806523bedf0cb72b2a5aa8d5a49c6bd08603"),
    "LOI": (4247471083, '"7156f92a0e45a617ea2929573405cf55-507"',
            "8079ece2184b630de55b6a3ff778b494a12e4e2c7c5025b2b3e1209a01cba0fa"),
}


def grid(header):
    require(header[:8] == b"II+\x00\x08\x00\x00\x00", "Unexpected BigTIFF format.")
    offset, = struct.unpack_from("<Q", header, 8)
    length, = struct.unpack_from("<Q", header, offset)
    tags = {}
    for i in range(length):
        pos = offset+8+20*i
        tag, typ, count, start = struct.unpack_from("<HHQQ", header, pos)
        if tag not in (256,257,258,259,262,273,277,278,279,339,33550,33922,34735,34736,42113):
            continue
        fmt = {2:"s",3:"H",4:"I",12:"d",16:"Q"}[typ]
        pointer = start if count * struct.calcsize("<"+fmt) > 8 else pos+12
        tags[tag] = struct.unpack_from("<"+str(count)+fmt, header, pointer)
    for tag, val in {256:92160,257:46080,258:8,259:1,262:1,277:1,278:1,339:1}.items():
        require(tags[tag] == (val,), "Unexpected raster layout.")
    require(len(tags[273]) == 46080 and set(tags[279]) == {92160} and tags[42113] == (b'0\0',),
            "Unsupported strips or nodata convention.")
    keys = {}
    for k, t, n, idx in zip(*(iter(tags[34735][4:]),)*4):
        if t == 0:
            keys[k] = idx
        elif t == 34736:
            keys[k] = tags[t][idx]
    require(keys[1025] == 1 and keys[3075] == 17 and keys[3078] == keys[3088] == keys[3089] == 0
            and keys[2057] == keys[2058] == 2439400, "Unexpected angular frame.")
    metres = keys[2057] * math.pi/180
    west, north = np.array(tags[33922][3:5])/metres
    d = tags[33550][0]/metres
    require(max(abs(west+180), abs(north-90), abs(d*256-1)) < 1e-8, "Unexpected global pixel alignment.")
    return tags[273], float(west), float(north), d


def load_rows(directory, fetch):
    directory.mkdir(parents=True, exist_ok=True)
    rows, headers, tasks = [], {}, []
    for kind, (size, tag, head_sha) in FILES.items():
        name = f"Mercury_MESSENGER_MDIS_Basemap_{kind}_Mosaic_Global_166m.tif"
        url = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/"+name
        head = directory/f"{kind}-head.bin"
        if fetch and not head.exists():
            download(head, url, HEAD, first=0, last=HEAD-1, size=size, etag=tag)
        require(digest(head) == head_sha, "GeoTIFF header hash mismatch.")
        strips, west0, north0, degree = grid(head.read_bytes())
        require(strips[-1]+92160 == size, "Global strip table does not match file size.")
        headers[kind] = {"url":url,"size":size,"multipartETag":tag,"headerSha256":head_sha,
                         "radiusM":2439400,"westEdgeDeg":west0,"northEdgeDeg":north0,
                         "degreesPerPixel":degree,"samplesPerRow":92160,"rows":46080,"nodata":0}
        for area, (west,south,east,north) in WINDOWS.items():
            # Eight preselected lines per area; use central 7.5 degrees of each.
            # Keep away from crop bounds so the PDS neighborhoods are all cached.
            col = round((west+0.25-west0)/degree)
            width = round((east-west-0.5)/degree)
            for k in range(8):
                row = round((north0-north)/degree) + (2*k+1)*128
                first = strips[row] + col
                path = directory/f"{kind}-{area}-{row}.bin"
                tasks.append((path, url, size, tag, first, width))
                rows.append((kind, area, path, north0-(row+.5)*degree,
                             west0+(col+.5+np.arange(width))*degree, first))

    def get_row(task):
        path, url, size, etag, first, width = task
        if not path.exists() and fetch:
            download(path,url,width,first=first,last=first+width-1,size=size,etag=etag)
        require(path.stat().st_size == width, "Truncated 8-bit mosaic row.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(get_row, tasks))
    return headers, rows


def detail(values):
    """Remove monotonic display stretches and broad brightness trends on valid spans."""
    good = np.isfinite(values)
    _, inverse, count = np.unique(values[good], return_inverse=True, return_counts=True)
    ranks = np.full(values.shape, np.nan)
    ranks[good] = (np.cumsum(count)-.5*count)[inverse] / good.sum()
    smooth = np.full(values.shape, np.nan)
    smooth[8:-8] = np.convolve(ranks, np.ones(17)/17, "valid")
    return ranks-smooth


def compare(tile, path, lat, lons, first):
    # The alternate PDS4 origin is one native sample west and one native line
    # north: at a fixed lon/lat it uses the next source column and row.
    dx_origin, dy_origin = tile.info["pds4MinusProducerInNativePixelWidthsEastNorth"]
    require(abs(dx_origin + 1) < .001 and abs(dy_origin - 1) < .001,
            "PDS4 transform discrepancy differs from the two candidates.")
    row = round((tile.north-lat) / tile.dy - .5)
    col = (lons-tile.west)/tile.dx-.5
    left = np.floor(col).astype(int)
    weight = col-left
    lo, hi = left.min()-2, left.max()+3
    global8 = np.fromfile(path, dtype=np.uint8).astype(float)
    features = {}
    native_rows = {}
    for dy in range(-2,3):
        start = 4*((row+dy)*tile.samples+lo)
        data, _ = tile.read_range(int(start),int(start + 4*(hi-lo+1)-1))
        values = np.frombuffer(data, dtype="<f4")
        native_rows[dy] = values
        for dx in range(-2,3):
            j = left-lo+dx
            a, b = values[j], values[j+1]
            candidate = np.where(np.isfinite(a)&np.isfinite(b)&(a>0)&(b>0), a*(1-weight)+b*weight, np.nan)
            features[(dx,dy)] = detail(candidate)
    # MAP.CAT's center formula is halfway between the two corner definitions.
    # Evaluate it directly on the original samples; a second interpolation of a
    # rectified array would blur the alternative unfairly.
    half_col = col + .5
    j = np.floor(half_col).astype(int) - lo
    weight = half_col - np.floor(half_col)
    first_row, second_row = native_rows[0], native_rows[1]
    valid_half = ((first_row[j]>0)&(first_row[j+1]>0)&(second_row[j]>0)&(second_row[j+1]>0))
    half = ((first_row[j]+second_row[j])*(1-weight) + (first_row[j+1]+second_row[j+1])*weight)*.5
    features[(.5,.5)] = detail(np.where(valid_half & np.isfinite(half), half, np.nan))
    features_global = detail(np.where(global8 > 0, global8, np.nan))
    valid = np.isfinite(features_global)
    for src in features.values():
        valid &= np.isfinite(src)
    require(valid.sum() >= 1000, "Too few common valid pixels in origin row control.")
    scores = {shift:float(np.corrcoef(features_global[valid], src[valid])[0,1]) for shift,src in features.items()}
    best = max(scores, key=scores.get)
    return {"latitudeNorth":float(lat),"firstCenterLongitudeEast":float(lons[0]),"lastCenterLongitudeEast":float(lons[-1]),
            "globalFirstByte":int(first),"globalBytes":path.stat().st_size,"globalRowSha256":digest(path),
            "sourceProductId":tile.name,"nativeZeroBasedCenterRow":row,"comparedPixels":int(valid.sum()),
            "bestNativeOffsetEastSouth":list(best),"peakDetailCorrelation":round(scores[best],5),
            "producerDetailCorrelation":round(scores[0,0],5),"missionCenterDetailCorrelation":round(scores[.5,.5],5),
            "pds4DetailCorrelation":round(scores[1,1],5)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path,help="Local Caloris directory with imagery/ and global-origin/.")
    parser.add_argument("output",type=Path)
    parser.add_argument("--expected",type=Path,help="Require the retained control row hashes and outcomes to match a prior receipt.")
    parser.add_argument("--fetch-global",action="store_true",help="Fetch only missing USGS headers and rows.")
    parser.add_argument("--rows-only",action="store_true",help="Cache USGS intervals before original PDS crops finish.")
    args=parser.parse_args()
    headers, rows = load_rows(args.cache/"global-origin", args.fetch_global)
    if args.rows_only:
        print(f"{len(rows)} local control rows verified.")
        return
    tiles = {(k,q):Tile(k,q,args.cache/"imagery",False) for k in FILES for q in ("NE","SE")}
    results = {k:{area:[] for area in WINDOWS} for k in FILES}
    for kind, area, path, lat, lons, first in rows:
        results[kind][area].append(compare(tiles[kind,"NE" if lat>=43.75 else "SE"],path,lat,lons,first))
    summary={}
    for k, areas in results.items():
        summary[k]={}
        for area, lines in areas.items():
            # A simple deterministic classification; keep the individual scores.
            informative=[v for v in lines if v["peakDetailCorrelation"] >= .55]
            producer=sum(v["producerDetailCorrelation"] - v["pds4DetailCorrelation"] >= .03 for v in informative)
            pds4=sum(v["pds4DetailCorrelation"] - v["producerDetailCorrelation"] >= .03 for v in informative)
            alternatives = ["producerDetailCorrelation","missionCenterDetailCorrelation","pds4DetailCorrelation"]
            decisive = {key:sum(v[key] - max(v[k] for k in alternatives if k != key) >= .03
                                for v in informative) for key in alternatives}
            summary[k][area]={"testedRows":len(lines),"informativeRows":len(informative),
                              "favorProducer":producer,"favorPds4":pds4,
                              "rowsFavoringCandidateOverBothAlternatives":decisive,
                              "exactBestProducer":sum(v["bestNativeOffsetEastSouth"]==[0,0] for v in lines),
                              "exactBestMissionCenter":sum(v["bestNativeOffsetEastSouth"]==[.5,.5] for v in lines),
                              "exactBestPds4":sum(v["bestNativeOffsetEastSouth"]==[1,1] for v in lines),
                              "twoCornerComparison":"producer favored" if producer>=6 else "PDS4 favored" if pds4>=6 else "inconclusive",
                              "threeOriginComparison":next((k for k,n in decisive.items() if n>=6),"inconclusive")}
    report={"status":"completed","reference":"USGS global display mosaics, 8-bit grayscale. This relative test compares separate distributed renderings of the same MESSENGER campaign and cannot establish absolute geodetic accuracy.",
            "method":"Compare fixed geographic positions on eight latitude lines per window. Convert original PDS 750 nm I/F to within-row ranks and remove a 17-pixel running mean in both products. Compare Pearson correlations over the same finite samples under native row/column offsets from minus two to plus two. The producer grid corresponds to (0,0), the MAP.CAT mission formula to (+0.5,+0.5) and the PDS4 grid to (+1,+1). The fractional candidate uses bilinear interpolation of the original samples. This grayscale test compares feature locations.",
            "thresholds":"A line is informative at peak correlation ≥0.55. A margin of ≥0.03 favors one origin; ≥6 of 8 lines are required for each product/window conclusion.",
            "sources":headers,"summary":summary,"rows":results}
    if args.expected and json.loads(args.expected.read_bytes()) != report:
        raise ValueError("USGS mosaic origin replay differs from the expected receipt.")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf8",newline="\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
