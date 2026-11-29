"""Test local MESSENGER image/DEM registration with held-out terrain lighting fits.

The shifts describe DEM location relative to the corresponding image feature:
east (+x), south (+y). A DEM-pixel uncertainty refers to raster sampling, not
the accuracy of an absolute Mercury position.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re

import numpy as np


WINDOWS = {
    "rim": (171, 40, 179, 48),
    "interior": (167, 28, 175, 36),
}
DEM_PPD = 64
IMAGE_PPD = 256
RADIUS_KM = 2439.4
SEARCH = 8
TILES = 4
LIMITS = {
    "minimumHeldOutCorrelation": 0.25,
    "minimumPeakMargin": 0.05,
    "alternatePeakMinimumDistanceCells": 5,
    "minimumInformativeTiles": 8,
    "maximumMedianOffsetCells": 2,
    "requiredFractionWithinThreeCells": 0.75,
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def gaussian(array, sigma):
    radius = math.ceil(3 * sigma)
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    filtered = array
    for axis in (0, 1):
        padding = [(0, 0), (0, 0)]
        padding[axis] = (radius, radius)
        filtered = np.apply_along_axis(
            np.convolve, axis, np.pad(filtered, padding, mode="reflect"), kernel, "valid"
        )
    return filtered


def bandpass(array):
    """Remove slowly varying albedo/terrain. Propagate incomplete spatial support."""
    valid = np.isfinite(array)
    values = np.where(valid, array, 0)
    passes = []
    for sigma in (1, 8):
        support = gaussian(valid.astype(float), sigma)
        passes.append(np.divide(gaussian(values, sigma), support,
                                out=np.full(array.shape, np.nan), where=support > 0.98))
    return passes[0] - passes[1]


def downsample_image(image, shape):
    ratio = image.shape[0] // shape[0]
    if ratio not in (4, 8) or image.shape != tuple(n * ratio for n in shape):
        raise ValueError("Image and elevation crop shapes do not match their grid contract.")
    image = image.reshape(shape[0], ratio, shape[1], ratio)
    valid = np.isfinite(image) & (image > 0)
    counts = valid.sum(axis=(1, 3))
    summed = np.where(valid, image, 0).sum(axis=(1, 3), dtype=float)
    reduced = np.divide(summed, counts, out=np.full(shape, np.nan), where=counts >= 0.75 * ratio * ratio)
    return bandpass(np.log(reduced))


def best_shifts(image, terrain):
    """Fit a local pair of lighting coefficients at every shift; score separate blocks.

    Every candidate uses identical valid pixels. Gradients are allowed either sign
    because different swaths of the mosaic have different illumination azimuths.
    """
    yg, xg = np.gradient(terrain)
    height, width = image.shape
    tiles = []
    shifts = [(dx, dy) for dy in range(-SEARCH, SEARCH + 1) for dx in range(-SEARCH, SEARCH + 1)]
    for row in range(TILES):
        for col in range(TILES):
            # Keep every compared DEM coordinate within the same tile.
            ys = np.arange(row * height // TILES + SEARCH + 2, (row + 1) * height // TILES - SEARCH - 2, 2)
            xs = np.arange(col * width // TILES + SEARCH + 2, (col + 1) * width // TILES - SEARCH - 2, 2)
            yy, xx = np.meshgrid(ys, xs, indexing="ij")
            y, x = yy.ravel(), xx.ravel()
            valid = np.isfinite(image[y, x])
            for dx, dy in shifts:
                valid &= np.isfinite(yg[y + dy, x + dx]) & np.isfinite(xg[y + dy, x + dx])
            y, x = y[valid], x[valid]
            training = ((y // 16 + x // 16) % 2) == 0
            testing = ~training
            result = {"row": row, "column": col, "trainSamples": int(training.sum()),
                      "testSamples": int(testing.sum()), "informative": False}
            tiles.append(result)
            if min(result["trainSamples"], result["testSamples"]) < 200:
                result["reason"] = "insufficient common valid support"
                continue
            yy_train, xx_train = y[training], x[training]
            yy_test, xx_test = y[testing], x[testing]
            train = image[yy_train, xx_train]
            test = image[yy_test, xx_test]
            train = train - train.mean()
            test = test - test.mean()
            norm = np.linalg.norm(test)
            scores = []
            for dx, dy in shifts:
                sx = xg[yy_train + dy, xx_train + dx]
                sy = yg[yy_train + dy, xx_train + dx]
                design = np.column_stack((sx - sx.mean(), sy - sy.mean()))
                coefficients = np.linalg.lstsq(design, train, rcond=None)[0]
                model = (coefficients[0] * xg[yy_test + dy, xx_test + dx]
                         + coefficients[1] * yg[yy_test + dy, xx_test + dx])
                model -= model.mean()
                denominator = norm * np.linalg.norm(model)
                scores.append(float(np.dot(model, test) / denominator) if denominator else -1.0)
            best = int(np.argmax(scores))
            dx, dy = shifts[best]
            distance = math.hypot(dx, dy)
            alternate = max(s for (cx, cy), s in zip(shifts, scores)
                            if math.hypot(cx - dx, cy - dy) >= LIMITS["alternatePeakMinimumDistanceCells"])
            gap = scores[best] - alternate
            resolved = (scores[best] >= LIMITS["minimumHeldOutCorrelation"]
                        and gap >= LIMITS["minimumPeakMargin"]
                        and max(abs(dx), abs(dy)) < SEARCH)
            result.update(bestDx=dx, bestDy=dy, offsetCells=round(distance, 4),
                          nominalCorrelation=round(scores[shifts.index((0, 0))], 4),
                          bestCorrelation=round(scores[best], 4), separatedPeakMargin=round(gap, 4),
                          informative=resolved)
    return tiles


def summarize(tiles):
    informative = [tile for tile in tiles if tile["informative"]]
    offsets = [tile["offsetCells"] for tile in informative]
    within = sum(d <= 3 for d in offsets)
    median = float(np.median(offsets)) if offsets else None
    passed = (len(offsets) >= LIMITS["minimumInformativeTiles"]
              and median <= LIMITS["maximumMedianOffsetCells"]
              and within / len(offsets) >= LIMITS["requiredFractionWithinThreeCells"])
    return {"informativeTiles": len(offsets), "tilesTested": len(tiles), "withinThreeCells": within,
            "medianOffsetCells": median,
            "medianDxCells": float(np.median([t["bestDx"] for t in informative])) if offsets else None,
            "medianDyCells": float(np.median([t["bestDy"] for t in informative])) if offsets else None,
            "maximumOffsetCells": max(offsets) if offsets else None,
            "blockSupportsNoLargeShift": passed}


def injected_control(terrain):
    gy, gx = np.gradient(terrain)
    # Reuse the acquired DEM's actual spatial spectrum, with known displacement.
    image = np.roll(gx + 0.65 * gy, (3, -4), axis=(0, 1))
    tiles = best_shifts(image, terrain)
    found = [t for t in tiles if t["informative"]]
    recovered = sum((t["bestDx"], t["bestDy"]) == (4, -3) for t in found)
    if len(found) < LIMITS["minimumInformativeTiles"] or recovered != len(found):
        raise ValueError("The known-shift control failed; registration result is unusable.")
    return {"expectedDxCells": 4, "expectedDyCells": -3, "informativeTiles": len(found),
            "exactRecoveries": recovered, "tilesTested": len(tiles)}


def verify_grid(name, imagery, elevation):
    west, south, east, north = WINDOWS[name]
    edges = elevation["edgesDegrees"]
    dshape = elevation["shape"]
    ishape = imagery["shape"]
    if not (dshape == [(north - south) * DEM_PPD, (east - west) * DEM_PPD]
            and ishape == [k * IMAGE_PPD // DEM_PPD for k in dshape]
            and imagery["pixelsPerDegree"] == IMAGE_PPD
            and imagery["boundsWestEastSouthNorth"] == [west, east, south, north]):
        raise ValueError(f"{name}: unexpected grid dimensions or imagery bounds.")
    img0_lat, img0_lon = imagery["firstCenterLatLon"]
    dem0_lon, dem0_lat = elevation["northwestCenterEastNorthDeg"]
    dlon, dlat = elevation["eastSouthPixelStepDeg"]
    edge_error = max(abs(edges[k] - v) for k, v in zip(("west", "south", "east", "north"), WINDOWS[name]))
    if abs(dlon * DEM_PPD - 1) > 1e-8 or abs(dlat * DEM_PPD + 1) > 1e-8:
        raise ValueError("DEM signed pixel steps differ from expected sampling.")
    # Compare all rows and columns. Average geographic centers of the 4 × 4
    # child image cells in each DEM footprint (the native source is rectified).
    ibin = IMAGE_PPD // DEM_PPD
    image_x = img0_lon + np.arange(ishape[1]) / IMAGE_PPD
    image_y = img0_lat - np.arange(ishape[0]) / IMAGE_PPD
    ex = np.max(abs(image_x.reshape(-1, ibin).mean(1) - (dem0_lon + np.arange(dshape[1]) * dlon)))
    ey = np.max(abs(image_y.reshape(-1, ibin).mean(1) - (dem0_lat + np.arange(dshape[0]) * dlat)))
    if max(edge_error, ex, ey) > 1e-8:
        raise ValueError(f"{name}: crop transforms disagree; refusing to area-average misregistered grids.")
    central_lat = (south + north) / 2
    cell_km = RADIUS_KM * math.pi / (180 * DEM_PPD)
    return {"westSouthEastNorthDeg": list(WINDOWS[name]), "imageGeographicShape": ishape,
            "demShape": dshape, "imageGeographicSamplesPerDemCell": ibin ** 2,
            "maxAreaCenterErrorDegreesXY": [float(ex), float(ey)],
            "maxEdgeErrorDegrees": edge_error, "yCellKm": cell_km,
            "xCellKmAtMiddleLatitude": cell_km * math.cos(math.radians(central_lat))}


def verified_array(path, expected_hash, shape):
    if digest(path) != expected_hash:
        raise ValueError(f"{path.name}: stored array differs from acquisition receipt.")
    array = np.load(path, allow_pickle=False)
    if list(array.shape) != shape or array.dtype != np.dtype("<f4"):
        raise ValueError(f"{path.name}: unexpected array shape or sample type.")
    return array


def gazetteer_masks(directory):
    """Locate the acquired cells within named features using MESSENGER Team geometry."""
    sources = read_json(directory/"retrieval.json")
    results = {}
    for feature in ("montes", "planitia"):
        filename = "caloris-" + feature + ".html"
        path = directory/filename
        actual = digest(path)
        if actual != sources[filename]["sha256"]:
            raise ValueError("Gazetteer source differs from its retrieval receipt.")
        html = path.read_text(encoding="utf-8")
        control = re.search(r'<option label="MESSENGER Team" value="(\d+)"\s+selected', html).group(1)
        wkt = re.search(r'class="wkt wkt-' + control + r'".*?(MULTIPOLYGON.*?)\s*</td>', html, re.S).group(1)
        geometry = wkt.removeprefix("MULTIPOLYGON").strip().replace("(", "[").replace(")", "]")
        polygons = json.loads(re.sub(r"(-?[\d.]+)\s+(-?[\d.]+)", r"[\1,\2]", geometry))
        coords = [pt for polygon in polygons for ring in polygon for pt in ring]
        west_positive = dict(re.findall(r'<tr class="geometry geom-' + control
                              + r' cs-7">\s*<th>(.*?)</th>\s*<td>\s*([\d.]+) &deg;', html))
        # MESSENGER polygon vertices are already east-positive. Verify against
        # the Gazetteer's default west-positive tabular limits rather than
        # converting vertex longitudes a second time.
        if ('Planetographic, +West' not in html
                or abs(max(pt[0] for pt in coords) - (360 - float(west_positive["Eastmost Longitude"]))) > .011
                or abs(min(pt[0] for pt in coords) - (360 - float(west_positive["Westmost Longitude"]))) > .011):
            raise ValueError("Could not establish the Gazetteer longitude convention.")
        result = results[feature] = {"source": sources[filename]["url"], "sha256": actual,
                                     "controlNetwork": "MESSENGER Team", "controlId": control, "windows": {}}
        for key, (w, s, e, n) in WINDOWS.items():
            xs = w + (np.arange((e-w)*DEM_PPD) + .5) / DEM_PPD
            ys = n - (np.arange((n-s)*DEM_PPD) + .5) / DEM_PPD
            masked = np.zeros((len(ys), len(xs)), dtype=bool)
            for polygon in polygons:
                filled = np.zeros_like(masked)
                for ring in polygon:
                    if ring[0] != ring[-1]:
                        raise ValueError("Open Gazetteer ring")
                    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                        crossed = (ys > min(y1, y2)) & (ys <= max(y1, y2))
                        if crossed.any():
                            crossing = x1 + (ys[crossed] - y1) * (x2 - x1) / (y2 - y1)
                            filled[crossed] ^= xs < crossing[:, None]
                masked |= filled
            areas = np.cos(np.radians(ys))
            result["windows"][key] = {"demCentersInNamedPolygon": int(masked.sum()), "demCenters": masked.size,
                                       "approxAreaFraction": float(np.dot(masked.sum(axis=1), areas)
                                                                   / (len(xs) * areas.sum()))}
    return results


def ailey_profile(array, ppd, product):
    """Describe relief and image structure at one independently catalogued crater."""
    east, north, radius = 177.9231, 45.5848, 11.5
    w, _, _, n = WINDOWS["rim"]
    km_deg = math.radians(1) * RADIUS_KM
    km_lon = km_deg * math.cos(math.radians(north))
    lon = w + (np.arange(array.shape[1]) + .5) / ppd
    lat = n - (np.arange(array.shape[0]) + .5) / ppd
    rows, cols = abs(lat - north) * km_deg < 2 * radius, abs(lon - east) * km_lon < 2 * radius
    x, y = np.meshgrid((lon[cols] - east) * km_lon, (lat[rows] - north) * km_deg)
    dist = np.hypot(x, y) / radius
    inner = (dist >= .2) & (dist < .6)
    rim = (dist >= .85) & (dist < 1.15)
    outer = (dist >= 1.4) & (dist < 1.8)
    values = array[np.ix_(rows, cols)].astype(float)
    angle = (np.arctan2(y, x) + math.pi) % (2 * math.pi)
    sector = np.floor(12 * angle / (2 * math.pi))
    if product == "DEM":
        plane = np.stack([np.ones(x.shape), x, y], axis=-1)
        valid = np.isfinite(values) & outer
        coeff = np.linalg.lstsq(plane[valid], values[valid], rcond=None)[0]
        values -= plane @ coeff
        reference = inner
        key = "medianDetrendedHeightM"
    else:
        log_image = np.full(values.shape, np.nan)
        np.log(values, out=log_image, where=np.isfinite(values) & (values > 0))
        south_grad, east_grad = np.gradient(gaussian(log_image, 1.0), km_deg/ppd, km_lon/ppd)
        values = np.abs(np.divide(east_grad*x - south_grad*y, radius*dist,
                                  where=dist > 0, out=np.full_like(dist, np.nan)))
        reference = outer
        key = "medianAbsRadialLogIFGradientPerKm"
    medians = {k: round(float(np.nanmedian(values[m])), 5)
               for k, m in [("inner", inner), ("rim", rim), ("outer", outer)]}
    diffs = [np.nanmedian(values[rim & (sector == i)]) - np.nanmedian(values[reference & (sector == i)])
             for i in range(12)]
    return {key: medians, "rimMinusReference": round(float(np.nanmedian(values[rim])
                                                         - np.nanmedian(values[reference])), 5),
            "referenceBand": "inner" if product == "DEM" else "outer",
            "sectorsAboveReference": int(np.sum(np.asarray(diffs) > 0)), "sectorsTested": 12}


def check(cache, images, heights, gazetteer):
    if images["status"] != "passed" or heights["status"] != "passed":
        raise ValueError("Both acquisition receipts must have passed.")
    if heights["grid"]["datumRadiusMeters"] != RADIUS_KM * 1000 or any(
            p["radiusM"] != RADIUS_KM * 1000 for p in images["products"]):
        raise ValueError("Inconsistent Mercury reference sphere.")
    terrains = {}
    coarse_terrains = {}
    grids = {}
    landmark = {"name": "Ailey", "source": "https://planetarynames.wr.usgs.gov/Feature/14953",
                "coordinateInventory": "https://asc-planetarynames-data.s3.us-west-2.amazonaws.com/MERCURY_nomenclature_center_pts.zip",
                "inventorySha256AtLookup": "9d92e87d103fdd07428e54b8e87c9479a0cdf1d506b72f50918cdb8c2ce7a620",
                "centerEastNorthDeg": [177.9231, 45.5848], "diameterKm": 23.0,
                "method": "The named crater center and diameter are fixed from the Gazetteer. Use local equirectangular distances on the Mercury sphere. Inner, rim and outer annuli span 0.2–0.6, 0.85–1.15 and 1.4–1.8 catalog radii. Remove a local DEM plane fit in the outer annulus. In each image, smooth log positive I/F at one image cell and examine the absolute radial gradient. Compare medians at the fixed location and separately in 12 sectors. A regional association cannot measure a coregistration offset.",
                "observations": {}}
    for name in WINDOWS:
        einfo = heights["windows"]["east-" + name]
        grids[name] = verify_grid(name, images["windows"][name], einfo)
        meters = verified_array(cache/"dem"/einfo["metersFilename"], einfo["metersNpySha256"], einfo["shape"])
        if name == "rim":
            landmark["observations"]["DEM"] = ailey_profile(meters, DEM_PPD, "DEM")
        terrains[name] = bandpass(meters.astype(float))
        rows, columns = meters.shape
        coarse_terrains[name] = bandpass(meters.reshape(rows//2, 2, columns//2, 2).mean(axis=(1,3), dtype=float))

    results = {}
    for name in WINDOWS:
        controls = injected_control(terrains[name])
        win = results[name] = {"nominalGrid": grids[name], "knownShiftControl": controls, "products": {}}
        win["coarseKnownShiftControl"] = injected_control(coarse_terrains[name])
        other = "interior" if name == "rim" else "rim"
        for kind in ("BDR", "LOI"):
            iwin = images["windows"][name]
            src = iwin[kind]
            raw = verified_array(cache/"imagery"/src["array"], src["npySha256"], iwin["shape"])
            if name == "rim":
                landmark["observations"][kind] = ailey_profile(raw, IMAGE_PPD, kind)
            image = downsample_image(raw, terrains[name].shape)
            tiles = best_shifts(image, terrains[name])
            good = summarize(tiles)
            wrong = summarize(best_shifts(image, terrains[other]))
            if wrong["blockSupportsNoLargeShift"]:
                raise ValueError(f"{name}, {kind}: a wrong-location control was classified as aligned.")
            coarse_image = downsample_image(raw, coarse_terrains[name].shape)
            coarse_tiles = best_shifts(coarse_image, coarse_terrains[name])
            coarse = summarize(coarse_tiles)
            coarse_wrong = summarize(best_shifts(coarse_image, coarse_terrains[other]))
            if coarse_wrong["blockSupportsNoLargeShift"]:
                raise ValueError(f"{name}, {kind}: coarse wrong-location control classified as aligned.")
            w, s, e, n = WINDOWS[name]
            for tile in tiles:
                lat = n - (tile["row"] + .5) * (n-s) / TILES
                lon = w + (tile["column"] + .5) * (e-w) / TILES
                tile["centerEastNorthDeg"] = [lon, lat]
                if "bestDx" in tile:
                    dx_km = tile["bestDx"] * grids[name]["yCellKm"] * math.cos(math.radians(lat))
                    dy_km = tile["bestDy"] * grids[name]["yCellKm"]
                    tile["offsetKm"] = round(math.hypot(dx_km, dy_km), 4)
            distances = [t["offsetKm"] for t in tiles if t["informative"]]
            good["medianOffsetKm"] = float(np.median(distances)) if distances else None
            good["maximumOffsetKm"] = max(distances) if distances else None
            win["products"][kind] = {"imageNpySha256": src["npySha256"],
                "elevationNpySha256": heights["windows"]["east-" + name]["metersNpySha256"],
                "observedShift": good, "tiles": tiles, "wrongLocationControl": {"demWindow": other, **wrong},
                "coarseDiagnostic": {"samplesPerDegree": 32, "cellSizeDividedByNativeCellSize": 2,
                    "observedShift": coarse, "wrongLocationControl": {"demWindow": other, **coarse_wrong}}}
    supported = [name + "/" + kind for name, win in results.items()
                 for kind, p in win["products"].items() if p["observedShift"]["blockSupportsNoLargeShift"]]
    return {"status": "completed", "empiricallySupportedPairs": supported, "testedPairs": 4,
            "referenceSphereRadiusKm": RADIUS_KM, "namedCraterContext": landmark,
            "namedFeatureLocator": gazetteer_masks(gazetteer),
            "locatorMethod": "IAU Gazetteer MESSENGER Team polygons. Count DEM cell centers inside each named region and weight each row by cos(latitude) for an approximate area fraction. These boundaries locate the test windows and are not precision geodetic control points.",
            "coordinateConvention": "Planetocentric degrees, east-positive longitude, north-up arrays. Positive dx is east and positive dy is south from the image feature to the corresponding DEM feature.",
            "sourceCornerCaution": "The archived bounds and PDS4 Cartesian upper-left corner disagree by about one native image pixel on each axis. The image acquisition receipt documents the adopted transform. Matching angular bin centers after rectification measures arithmetic consistency.",
            "method": "Only positive finite I/F is used. A DEM cell must contain at least 12 of its 16 valid rectified reflectance samples. The fit uses log mean reflectance and terrain slopes, band-limited with 1- and 8-cell Gaussian filters. In 16 disjoint tiles per region, a local east/west and north/south slope mixture is fit at every integer offset using alternating 16-cell blocks, and its Pearson correlation is scored on the other blocks. The two coefficients absorb local illumination direction. Each candidate uses the same pixels. Border and low-support pixels are excluded. A boundary peak cannot resolve the shift.",
            "acceptanceLimits": LIMITS, "searchRadiusDemCellsPerAxis": SEARCH,
            "coarseDiagnosticMethod": "Repeat on a grid at 32 samples per degree, averaging 2×2 elevation cells and 8×8 rectified reflectance cells before band-limiting. Same thresholds and search window measured in these coarser cells. A coarse match establishes only that scale of relative agreement.",
            "controlInterpretation": "The paired test uses observed images and terrain. The positive control shifts a synthetic illumination proxy built from the observed DEM; it tests sign conventions and sensitivity. The wrong-location control compares the real image against slopes from the other geographic box.",
            "limits": "Reported integer offsets measure how well resolved local morphology can be matched at 64 pixels per degree. Lighting, residual albedo, shadows and terrain interpolation can move or weaken a peak. These measurements test relative registration in two windows. Both products share MESSENGER image control. They do not measure independent absolute geodetic accuracy, subcell accuracy, or alignment over the whole basin.",
            "windows": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Local Caloris cache with imagery/ and dem/ subdirectories.")
    parser.add_argument("imagery_receipt", type=Path)
    parser.add_argument("elevation_receipt", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gazetteer", type=Path, help="Folder with pinned Caloris feature HTML and retrieval.json.")
    parser.add_argument("--expected", type=Path, help="Require source identity, controls and numerical results to match a prior receipt.")
    args = parser.parse_args()
    report = check(args.cache, read_json(args.imagery_receipt), read_json(args.elevation_receipt),
                   args.gazetteer or args.cache.parent/"rights")
    report["inputReceiptSha256"] = {"imagery": digest(args.imagery_receipt), "elevation": digest(args.elevation_receipt)}
    if args.expected and read_json(args.expected) != report:
        raise ValueError("Alignment replay differs from its expected receipt.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"output": str(args.output), "supported": report["empiricallySupportedPairs"]}))
