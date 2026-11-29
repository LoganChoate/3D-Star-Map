"""Verify Caloris elevation windows against the USGS GeoTIFF and original PDS IMG.

Run with CACHE REPORT --fetch to acquire pinned, bounded source ranges. Omit
--fetch for offline replay. An existing expected report may be supplied via
--expected. No full-globe file or whole-object cryptographic hash is assumed.
"""
import argparse
import hashlib
import http.client
import json
import math
from pathlib import Path
import re
import struct
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import numpy as np

from catalog_acquire import digest


PRODUCT = "MSGR_DEM_USG_SC_I_V02"
PDS_BASE = "https://planetarydata.jpl.nasa.gov/img/data/messenger/MDIS/MDIS/messdem_1001/DEM/GLOBAL/IMG/"
LABEL_URL = PDS_BASE + PRODUCT + ".LBL"
LABEL_SHA = "6433d227b380cfe86b6589a5bed2f3623351475bf49b6d85c95cea093a4bef14"
SOURCE_NAME = "Mercury_Messenger_USGS_DEM_Global_665m_v2.tif"
TIFF_URL = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/" + SOURCE_NAME
SOURCES = {
    "tiff": (TIFF_URL, 530934581, '"310bf08bf1388369d2e31b1379739bf4-64"'),
    "pds": (PDS_BASE + PRODUCT + ".IMG", 530841600, '"1fa40000-53a22759bd800"'),
}
HEADER_LENGTH = 131072
HEADER_SHA = "bdc1c8d3b9285d3413ea9201be1034efeb8fd8043058f09541f21c6be4586ae3"
WINDOWS = {
    "east-rim": (171, 40, 179, 48),
    "east-interior": (167, 28, 175, 36),
}
ERRATA_URL = ("https://astrogeology.usgs.gov/ckan/dataset/75db9745-e9c5-4a6d-8dea-39f704a163cc/"
              "resource/77dbcb13-9f8e-4537-8fb9-325fe8bad612/download/mess_dem_version2_errata_v2.docx")
ERRATA_SHA = "5ac7ec720e6627e6ca0f7fc009b20a14b8d06a3718aff3ed1943949248584dee"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def download(path, url, limit, *, first=None, last=None, size=None, etag=None):
    headers = {"User-Agent": "GalaxyMap-Caloris-SourceReview/1.0", "Accept-Encoding": "identity"}
    if first is not None:
        headers.update({"Range": f"bytes={first}-{last}", "If-Match": etag})
    for attempt in range(4):
        try:
            with urlopen(Request(url, headers=headers), timeout=30) as response:
                if first is not None:
                    expected = f"bytes {first}-{last}/{size}"
                    require(response.status == 206 and response.headers.get("Content-Range") == expected
                            and response.headers.get("ETag") == etag, "Source identity or range changed")
                data = response.read(limit + 1)
                require(0 < len(data) <= limit and (first is None or len(data) == last-first+1),
                        "Oversized or incomplete source response")
            temp = path.with_suffix(path.suffix + ".part")
            temp.write_bytes(data)
            temp.replace(path)
            return
        except (HTTPError, URLError, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            if attempt == 3 or isinstance(exc, HTTPError) and exc.code not in {408, 429, 500, 502, 503, 504}:
                raise
            time.sleep(2 ** attempt)


def retained(cache, kind, first, last, fetch, ranges):
    url, size, etag = SOURCES[kind]
    require(0 <= first <= last < size, "Byte request out of bounds")
    path = cache / f"{kind}-{first}-{last}.bin"
    length = last-first+1
    if not path.exists() and fetch:
        download(path, url, length, first=first, last=last, size=size, etag=etag)
    data = path.read_bytes()
    require(len(data) == length, f"Truncated input {path}")
    ranges.append({"source": kind, "firstByte": first, "lastByteInclusive": last,
                   "sha256": hashlib.sha256(data).hexdigest()})
    return data


def label_fields(label):
    values = dict(re.findall(r"^\s*(\^?[A-Z_]+)\s*=\s*([^\r\n]+)", label, re.MULTILINE))
    needed = {"PRODUCT_ID": f'"{PRODUCT}"', "PRODUCER_ID": "USGS", "SAMPLE_TYPE": "LSB_INTEGER",
              "SCALING_FACTOR": "0.5", "OFFSET": "0.0", "MISSING_CONSTANT": "-32768", "UNIT": "METER",
              "LINES": "11520", "LINE_SAMPLES": "23040", "RECORD_BYTES": "46080", "BANDS": "1",
              "SAMPLE_BITS": "16", "CENTER_LONGITUDE": "180.0 <deg>", "CENTER_LATITUDE": "0.0 <deg>",
              "A_AXIS_RADIUS": "2439.4 <km>", "C_AXIS_RADIUS": "2439.4 <km>", "MAP_RESOLUTION": "64.0 <pix/deg>",
              "COORDINATE_SYSTEM_NAME": "PLANETOCENTRIC", "POSITIVE_LONGITUDE_DIRECTION": "EAST",
              "MAP_PROJECTION_TYPE": '"SIMPLE CYLINDRICAL"', "^IMAGE": f'"{PRODUCT}.IMG"'}
    for key, value in needed.items():
        require(values.get(key, "").strip() == value, f"Unexpected PDS label field {key}")
    return values


def tiff_tags(header):
    # Only this pinned, little-endian ClassicTIFF product is supported.
    require(header[:4] == b"II*\0", "Unexpected TIFF header")
    ifd, = struct.unpack_from("<I", header, 4)
    count, = struct.unpack_from("<H", header, ifd)
    tags = {}
    for index in range(count):
        pos = ifd+2+12*index
        number, typ, length, offset = struct.unpack_from("<HHII", header, pos)
        form = {2:"s", 3:"H", 4:"I", 12:"d"}[typ]
        size = length*struct.calcsize("<"+form)
        start = pos+8 if size <= 4 else offset
        require(0 <= start <= len(header)-size, "TIFF field exceeds pinned header range")
        tags[number] = (header[start:start+size].rstrip(b"\0").decode("ascii") if typ == 2
                        else struct.unpack_from(f"<{length}{form}", header, start))
    return tags


def grid_info(tags):
    for key, value in {256:23040, 257:11520, 258:16, 259:1, 277:1, 278:1, 339:2}.items():
        require(tags[key] == (value,), f"Unexpected TIFF tag {key}")
    width, height = tags[256][0], tags[257][0]
    require(set(tags[279]) == {width*2} and len(tags[273]) == len(tags[279]) == height,
            "Unexpected TIFF strip table")
    require(all(a + width*2 == b for a,b in zip(tags[273],tags[273][1:])), "Noncontiguous TIFF strips")
    require(tags[273][-1] + width*2 == SOURCES["tiff"][1], "TIFF length differs")
    geokeys = tags[34735]
    decoded = {}
    for index in range(geokeys[3]):
        key, source, length, offset = geokeys[4+4*index:8+4*index]
        decoded[key] = offset if not source else tags[source][offset:offset+length]
    require(decoded[1025] == 1 and decoded[3075] == 17, "Expected pixel-area equirectangular")
    require(decoded[2057] == decoded[2058] == (2439400.,), "Inconsistent TIFF reference sphere")
    require(decoded[3088] == (180.,) and decoded[3089] == decoded[3078] == (0.,)
            and decoded[3082] == decoded[3083] == (0.,) and decoded[3076] == 9001,
            "Unexpected projection origin, false offsets, standard parallel or projected units")
    require(tags[33922][:3] == (0.,0.,0.) and tags[33550][0] == tags[33550][1],
            "Expected upper-left corner tiepoint and square projected pixels")
    items = {item.get("role"):float(item.text) for item in ElementTree.fromstring(tags[42112])}
    require(items == {"offset":0., "scale":.5} and tags[42113] == "-32768", "GeoTIFF height transform differs")
    corner_x, corner_y = tags[33922][3:5]
    m = tags[33550][0]
    deg_per_m = 180/(math.pi*decoded[2057][0])
    return {"westernEdgeDeg":180+corner_x*deg_per_m, "northernEdgeDeg":corner_y*deg_per_m,
            "degreePerPixel":m*deg_per_m, "geotiffTiepointMeters":[corner_x,corner_y],
            "projectedMetersPerPixel":m, "datumRadiusMeters":decoded[2057][0],
            "degreesEastCentralMeridian":180, "width":width, "height":height,
            "rasterType":"PixelIsArea", "orientation":"North up, positive east, planetocentric"}


def extract():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--expected", type=Path)
    args = parser.parse_args()
    cache = args.cache
    cache.mkdir(parents=True, exist_ok=True)
    for filename, url, pin in [(PRODUCT + ".LBL", LABEL_URL, LABEL_SHA), ("version2-errata.docx", ERRATA_URL, ERRATA_SHA)]:
        path = cache / filename
        if args.fetch and not path.exists():
            download(path, url, 2*1024*1024)
        require(digest(path) == pin, f"Wrong source metadata {filename}")
    label = label_fields((cache / (PRODUCT + ".LBL")).read_text(encoding="ascii"))
    ranges = []
    header = retained(cache, "tiff", 0, HEADER_LENGTH-1, args.fetch, ranges)
    require(hashlib.sha256(header).hexdigest() == HEADER_SHA, "Wrong USGS TIFF header")
    tags = tiff_tags(header)
    grid = grid_info(tags)
    windows = {}
    for name, (west, south, east, north) in WINDOWS.items():
        d, lat0, lon0 = grid["degreePerPixel"], grid["northernEdgeDeg"], grid["westernEdgeDeg"]
        left,right = [round((v-lon0)/d) for v in (west,east)]
        top,bottom = [round((lat0-v)/d) for v in (north,south)]
        cols, rows = right-left, bottom-top
        require(rows == cols == 512 and 0<=top<bottom<=grid["height"] and 0<=left<right<=grid["width"],
                "Unexpected crop bounds")
        raw = np.empty((rows, cols), dtype="<i2")
        for y in range(top, bottom, 128):
            block_rows = min(128,bottom-y)
            first = tags[273][y]
            last = tags[273][y+block_rows-1] + tags[279][y+block_rows-1]-1
            data = retained(cache, "tiff", first, last, args.fetch, ranges)
            raw[y-top:y-top+block_rows] = np.frombuffer(data,dtype="<i2").reshape(block_rows,grid["width"])[:,left:right]
        controls = []
        for y in [top, (top+bottom)//2, bottom-1]:
            start = y*int(label["RECORD_BYTES"]) + left*2
            reference = retained(cache, "pds", start, start+cols*2-1, args.fetch, ranges)
            require(reference == raw[y-top].tobytes(), f"PDS IMG cross-check failed for {name} row {y}")
            controls.append({"globalRowZeroBased":y, "matchedSamples":cols})
        mask = raw == int(label["MISSING_CONSTANT"])
        meters = raw.astype("<f4")*float(label["SCALING_FACTOR"])+float(label["OFFSET"])
        meters[mask] = np.nan
        valid = meters[~mask]
        require(valid.size and float(label["MINIMUM"]) <= np.min(valid) < np.max(valid) <= float(label["MAXIMUM"]),
                "Height outside declared native range")
        out = cache / (name+"-elevation.npy")
        np.save(out, meters, allow_pickle=False)
        edges = {"west":lon0+left*d, "south":lat0-bottom*d, "east":lon0+right*d, "north":lat0-top*d}
        require(max(abs(edges[k]-v) for k,v in zip(("west","south","east","north"),WINDOWS[name])) < 1e-8,
                "GeoTIFF corner does not recover requested PDS window")
        # PDS line/sample projection offsets describe pixel centers. Test NW
        # and SE independently of the GeoTIFF pixel-area corner transform.
        ppd = float(label["MAP_RESOLUTION"].split()[0])
        sample_offset = float(label["SAMPLE_PROJECTION_OFFSET"].split()[0])
        line_offset = float(label["LINE_PROJECTION_OFFSET"].split()[0])
        central_lon = float(label["CENTER_LONGITUDE"].split()[0])
        central_lat = float(label["CENTER_LATITUDE"].split()[0])
        center_errors = []
        for row, column in ((top,left), (bottom-1,right-1)):
            pds_lon = central_lon+(column-sample_offset)/ppd
            pds_lat = central_lat+(line_offset-row)/ppd
            center_errors.extend([abs(pds_lon-(lon0+(column+.5)*d)), abs(pds_lat-(lat0-(row+.5)*d))])
        require(max(center_errors)<1e-8, "PDS and GeoTIFF pixel centers disagree")
        windows[name] = {"edgesDegrees":edges, "requestedEdgesWestSouthEastNorth":list(WINDOWS[name]),
                         "northwestCenterEastNorthDeg":[edges["west"]+d/2, edges["north"]-d/2],
                         "maximumPdsTiffCornerCenterDifferenceDegrees":max(center_errors),
                         "shape":[rows,cols], "globalOriginColumnRowZeroBased":[left,top], "eastSouthPixelStepDeg":[d,-d],
                         "valid":int(valid.size), "missing":int(np.sum(mask)), "minMeters":float(valid.min()),
                         "maxMeters":float(valid.max()), "medianMeters":float(np.median(valid)),
                         "PDSControlRows":controls, "rawDnCroppedSha256":hashlib.sha256(raw.tobytes()).hexdigest(),
                         "metersFilename":out.name, "metersNpySha256":digest(out)}
    report = {"status":"passed", "productId":PRODUCT, "dataSetId":label["DATA_SET_ID"].strip('"'), "archiveProductVersion":2,
              "productPage":"https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m",
              "publishedTiffUrl":"https://planetarymaps.usgs.gov/mosaic/" + SOURCE_NAME,
              "pdsLabel":{"url":LABEL_URL,"sha256":LABEL_SHA,"producer":label["PRODUCER_ID"].strip(),
                          "productCreationTime":label["PRODUCT_CREATION_TIME"].strip(),
                          "observationStart":label["START_TIME"].strip(),"observationStop":label["STOP_TIME"].strip()},
              "versionErrata":{"url":ERRATA_URL,"sha256":ERRATA_SHA,
                               "note":"V02 applies the one-sigma point-cloud filter and matches the DEM used for the MDIS cartographic products."},
              "sources":{name:{"url":url,"fullObjectBytes":size,"etag":tag} for name,(url,size,tag) in SOURCES.items()},
              "grid":grid,"height":{"units":"m above 2439.4 km reference sphere","signedStoredBits":16,
                                     "storedMissing":-32768,"multiplierMetersPerDN":.5,"offsetMeters":0},
              "windows":windows, "retainedRanges":ranges,
              "retainedRangeBytes":sum(r["lastByteInclusive"]-r["firstByte"]+1 for r in ranges),
              "scope":"Regional bounded reads. PDS IMG supplies three independent byte rows per crop for a file equivalence check. Both distributions represent the same DEM."}
    if args.expected:
        require(report == json.loads(args.expected.read_bytes()), "Checks differ from saved evidence")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.report.with_suffix(args.report.suffix + ".tmp")
    temporary.write_bytes((json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8"))
    temporary.replace(args.report)
    print(json.dumps({name:[w["minMeters"],w["maxMeters"],w["missing"]] for name,w in windows.items()}))


if __name__ == "__main__":
    extract()
