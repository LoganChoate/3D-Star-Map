"""Replay integrity, topology and coverage checks for the moon review inputs."""

import argparse
import csv
from io import TextIOWrapper
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np

from catalog_acquire import verified_input, write_json
from catalog_ingest import read_json


def capture(path, name):
    receipt = read_json(path / "receipts" / f"{name}.json")
    return verified_input(path, receipt), receipt


def read_mesh(stream):
    vertices, faces = [], []
    for raw in stream:
        parts = raw.split()
        if not parts or raw.startswith(b"#"):
            continue
        if parts[0] == b"v":
            vertices.append(tuple(map(float, parts[1:])))
        elif parts[0] == b"f":
            faces.append(tuple(int(field.split(b"/", 1)[0]) - 1 for field in parts[1:]))
        else:
            raise ValueError(f"Unexpected OBJ record: {parts[0]!r}")
    xyz, indices = np.asarray(vertices), np.asarray(faces)
    if xyz.ndim != 2 or xyz.shape[1] != 3 or not np.isfinite(xyz).all():
        raise ValueError("Invalid model vertices.")
    if indices.ndim != 2 or indices.shape[1] != 3 or indices.min() < 0 or indices.max() >= len(xyz):
        raise ValueError("Invalid triangle references.")
    a, b, c = xyz[indices].transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    if not (np.linalg.norm(cross, axis=1) > 0).all():
        raise ValueError("Mesh has zero-area triangles.")
    directed = np.column_stack((indices.ravel(), indices[:, [1, 2, 0]].ravel()))
    edge_codes = np.sort(directed[:, 0] * len(xyz) + directed[:, 1])
    opposite_codes = np.sort(directed[:, 1] * len(xyz) + directed[:, 0])
    if np.any(edge_codes[1:] == edge_codes[:-1]) or not np.array_equal(edge_codes, opposite_codes):
        raise ValueError("Mesh has a boundary, duplicate edge or inconsistent winding.")
    volume = float(np.einsum("ij,ij->", a, cross) / 6)
    if volume <= 0:
        raise ValueError("Mesh is not outward-facing.")
    stats = {"vertices": len(xyz), "triangles": len(indices), "outwardClosedSurface": True,
             "axisExtentsKm": np.ptp(xyz, axis=0).tolist(), "meshVolumeKm3": volume}
    return stats, (a + b + c) / 3, np.linalg.norm(cross, axis=1) / 2


def one_archive_member(archive, suffix):
    candidates = [name for name in archive.namelist() if name.lower().endswith(suffix)]
    if len(candidates) != 1:
        raise ValueError(f"Expected exactly one archive member matching {suffix}.")
    return candidates[0]


def sbmt(path, body):
    label, label_receipt = capture(path, f"{body}-label")
    shape, shape_receipt = capture(path, f"{body}-shape")
    coloring, color_receipt = capture(path, f"{body}-coloring")
    text = label.read_text(encoding="utf-8")
    if not re.search(rf"^TARGET\s*=\s*{body.upper()}\b", text, re.M):
        raise ValueError("SBMT detached label has the wrong target.")
    model = re.search(r"^SRCMOD\s*=\s*([^\s]+\.obj)\b", text, re.M)
    if not model:
        raise ValueError("SBMT detached label does not identify the source OBJ.")
    filename = model[1]
    with ZipFile(shape) as archive:
        file = one_archive_member(archive, filename.lower())
        if Path(file).name != filename:
            raise ValueError("Shape member differs from the label.")
        with archive.open(file) as stream:
            geometry, centers, areas = read_mesh(stream)
            geometry["filename"] = file
    with ZipFile(coloring) as archive:
        file = one_archive_member(archive, Path(filename).with_suffix(".csv").name.lower())
        with TextIOWrapper(archive.open(file), encoding="utf-8-sig", newline="") as stream:
            coloring_stats = read_coloring(stream, centers, areas)
    return {"status": "passed", "geometry": geometry, "coloring": {"filename": file, **coloring_stats},
            "receipts": [label_receipt, shape_receipt, color_receipt]}


def read_coloring(stream, centers, areas):
    reader = csv.reader(stream)
    header = [field.strip() for field in next(reader)]
    units = [field.strip() for field in next(reader)]
    points = [header.index(axis) for axis in ("X", "Y", "Z")]
    albedo_index = header.index("Albedo")
    if any(units[index] != "km" for index in points):
        raise ValueError("Unexpected coloring centroid units.")
    rows = 0
    samples = np.empty((len(centers), 4))
    for row in reader:
        if not row:
            continue
        if rows >= len(samples):
            raise ValueError("Coloring has more rows than the model has facets.")
        samples[rows] = [float(row[index]) for index in [*points, albedo_index]]
        rows += 1
    if rows != len(centers) or not np.isfinite(samples[:, :3]).all():
        raise ValueError("Coloring is missing positions or facets.")
    largest = float(np.linalg.norm(samples[:, :3] - centers, axis=1).max())
    if largest > 1e-5:
        raise ValueError(f"Coloring facet centroids are not registered to the mesh: {largest} km.")
    albedo = samples[:, 3]
    valid = np.isfinite(albedo) & (albedo >= 0)
    if not np.any(valid):
        raise ValueError("Coloring table has no reported albedo.")
    return {"columns": header, "rows": rows, "centroidMaxDifferenceKm": largest,
            "finiteAlbedoRows": int(np.count_nonzero(valid)), "missingAlbedoRows": int(np.count_nonzero(~valid)),
            "finiteAlbedoSurfaceFraction": float(areas[valid].sum() / areas.sum()),
            "relativeAlbedoRange": [float(albedo[valid].min()), float(albedo[valid].max())]}


def dsk(path, name, target, frame):
    import spiceypy as spice

    file, receipt = capture(path, name)
    handle = spice.dasopr(str(file))
    try:
        segment = spice.dlabfs(handle)
        descriptor = spice.dskgd(handle, segment)
        vertices, triangles = spice.dskz02(handle, segment)
        if descriptor.center != target or spice.frmnam(descriptor.frmcde) != frame:
            raise ValueError(f"Unexpected target or reference frame in {name}.")
        return {"receipt": receipt, "naifId": target, "frame": frame, "vertices": vertices, "triangles": triangles}
    finally:
        spice.dascls(handle)


def run(root):
    import rasterio
    from rasterio.windows import Window

    raster, raster_receipt = capture(root / "usgs", "phobos-viking-mosaic")
    with rasterio.open(raster) as dataset:
        dimensions = [dataset.width, dataset.height]
        assert dimensions == [14400, 7200] and dataset.nodata == 0 and dataset.count == 1
        step = 900
        # Decode every strip, including missing pixels, without loading the whole raster.
        observed = sum(np.count_nonzero(~np.ma.getmaskarray(dataset.read(1, masked=True, window=Window(
            0, row, dataset.width, min(step, dataset.height - row)))))
            for row in range(0, dataset.height, step))
        mosaic = {"receipt": raster_receipt, "dimensions": dimensions, "metersPerPixel": dataset.res[0],
                  "nodata": 0, "observedOrFilledPixels": int(observed), "usableRasterFraction": observed / np.prod(dimensions)}
    fallback, fallback_receipt = capture(root / "pds", "thomas-pds4-shapes")
    with ZipFile(fallback) as archive:
        if archive.testzip():
            raise ValueError("The Thomas archive failed its CRC check.")
        label = ElementTree.fromstring(archive.read(one_archive_member(archive, "/m2deimosm.xml")))
        namespace = {"p": label.tag.split("}")[0].lstrip("{")}
        mosaic_id = label.findtext(".//p:logical_identifier", namespaces=namespace)
        axes = [int(element.text) for element in label.findall(".//p:Axis_Array/p:elements", namespace)]
        image_file = one_archive_member(archive, "/m2deimosm.fit")
        assert axes == [720, 1440] and mosaic_id.endswith(":m2deimosm_fit")
        image = archive.read(image_file)
        header = {image[i:i+8].strip(): image[i+10:i+30].strip() for i in range(0, 2880, 80)}
        if (header.get(b"BITPIX"), header.get(b"NAXIS1"), header.get(b"NAXIS2"), len(image)) != (
            b"8", b"1440", b"720", 2880 + 1440 * 720
        ):
            raise ValueError("Unexpected Thomas mosaic FITS layout.")
        nonblack = 1 - image[2880:].count(0) / (1440 * 720)
    return {"status": "passed", "phobosUsgsMosaic": mosaic,
            "deimosThomasArchive": {"receipt": fallback_receipt, "mosaicLid": mosaic_id,
                                    "rasterDimensions": axes[::-1], "imageFilename": Path(image_file).name,
                                    "nonBlackPixelFraction": nonblack},
            "fallbackDsk": {"phobos": dsk(root / "naif", "phobos-willner-dsk", 401, "IAU_PHOBOS"),
                            "deimos": dsk(root / "naif", "deimos-thomas-dsk", 402, "IAU_DEIMOS")},
            "sbmt": {body: sbmt(root / "sbmt", body) for body in ("phobos", "deimos")}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = run(args.root)
    write_json(args.output, result)
    for body, record in result["sbmt"].items():
        print(body, record["geometry"], record["coloring"])
