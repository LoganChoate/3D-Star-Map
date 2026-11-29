"""Export a verified Blender moon to its workstation-only desktop surface pack.

blender --background --disable-autoexec BODY.blend --python-exit-code 1
  --python scripts/export_martian_moon_runtime.py -- BODY LIBRARY MANIFEST
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile

import bpy
from mathutils import Vector
import numpy as np

DOCS = Path(__file__).resolve().parents[1] / "docs"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def app_axes(vectors):
    # Y-up, east toward -Z. This is a proper rotation preserving triangle winding.
    result = np.asarray(vectors)[..., [0, 2, 1]].copy()
    result[..., 2] *= -1
    return result


def export(body, library, manifest):
    approved = json.loads((DOCS / "phase7-martian-moons-blender-results.json").read_bytes())["moons"][body]
    project = approved["project"]
    review = approved["savedFileAndMediaVerification"]
    blend = Path(bpy.data.filepath).resolve()
    if digest(blend) != project["sha256"] or project["sha256"] != review["blendSha256"] or review["status"] != "passed":
        raise ValueError("The open Blender file differs from the reviewed master.")
    surface, = [o for o in bpy.data.objects if o.get("catalog_id") == project["catalogId"]]
    mesh = surface.data
    nv, nf = len(mesh.vertices), len(mesh.polygons)
    if (nv, nf, len(mesh.loops)) != (project["vertices"], project["triangles"], project["triangles"] * 3):
        raise ValueError("The geometry differs from the reviewed mesh.")
    positions = np.empty((nv, 3), dtype="<f4")
    normals = np.empty_like(positions)
    triangles = np.empty((nf, 3), dtype="<i4")
    values = np.empty(nf, dtype="<f4")
    known = np.empty(nf, dtype=np.bool_)
    mesh.vertices.foreach_get("co", positions.ravel())
    mesh.vertices.foreach_get("normal", normals.ravel())
    mesh.loops.foreach_get("vertex_index", triangles.ravel())
    mesh.attributes["SBMT relative albedo"].data.foreach_get("value", values)
    mesh.attributes["Reflectance reported"].data.foreach_get("value", known)
    if (np.count_nonzero(known) != project["knownReflectanceFaces"] or not np.isfinite(values[known]).all()
            or np.min(values[known]) < 0 or np.max(values[known]) > 1):
        raise ValueError("Invalid reflectance or missing-data mask.")
    values[~known] = -1
    positions = app_axes(positions)
    normals = np.rint(np.clip(app_axes(normals), -1, 1) * 32767).astype("<i2")
    distances = np.linalg.norm(positions.astype(np.float64), axis=1)
    radius = distances.max()
    visibility = project["solarVisibility"]
    motion = {"historicalEpochTdbJd": project["julianDateTdb"], "periodSeconds": project["frames"] / project["fps"]}
    for item in review["scenes"]:
        scene = bpy.data.scenes[item["scene"]]
        bpy.context.window.scene = scene
        scene.frame_set(1)
        camera = scene.camera
        sun, = [o for o in scene.objects if o.type == "LIGHT"]
        key = "scientific" if item["historicalSun"] else "litTurntable" if item["cameraOrbits"] else "artistic"
        # Both approved rigs start at an identity transform. In background Blender
        # inactive scenes can retain stale, unevaluated matrix_world caches.
        for actor in (camera, sun):
            parent = actor.parent
            if parent and (parent.parent or np.linalg.norm(parent.location) > 1e-6
                           or np.linalg.norm(parent.rotation_euler) > 1e-6 or not np.allclose(parent.scale, 1)):
                raise ValueError("Unexpected initial inspection rig transform.")
        camera_position = app_axes(camera.location) / radius
        if not np.isclose(np.linalg.norm(camera_position), 5, rtol=1e-5):
            raise ValueError("Invalid initial inspection camera distance.")
        motion[key] = {"camera": camera_position.tolist(),
                       "sun": app_axes(sun.rotation_euler.to_quaternion() @ Vector((0, 0, 1))).tolist(),
                       "sunEnergy": sun.data.energy}
        motion["orthographicSpan"] = camera.data.ortho_scale / radius
        if camera.data.type != "ORTHO" or sun.data.type != "SUN" or scene.frame_end != project["frames"]:
            raise ValueError("Unsupported camera, lamp or timeline.")
    library = library.resolve()
    if library.is_relative_to(DOCS.parent.resolve()):
        raise ValueError("Write model-derived packs outside the application repository.")
    library.mkdir(parents=True, exist_ok=True)
    destination = library / (body + ".surface")
    with tempfile.TemporaryDirectory(dir=library) as temp:
        staged = Path(temp) / destination.name
        with staged.open("wb") as stream:
            stream.write(struct.pack("<8sII", b"GMMSRF01", nv, nf))
            stream.write(positions.tobytes(order="C"))
            stream.write(normals.tobytes(order="C"))
            stream.write(bytes((-stream.tell()) % 4))
            stream.write(triangles.tobytes(order="C"))
            stream.write(values.tobytes(order="C"))
        if digest(blend) != project["sha256"]:
            raise ValueError("The reviewed master changed during export.")
        os.replace(staged, destination)
    missing_fill = None
    if not known.all():
        unknown, = [m for m in mesh.materials if m.name.startswith("Unknown reflectance")]
        diffuse, = [n for n in unknown.node_tree.nodes if n.type == "BSDF_DIFFUSE"]
        rgb = tuple(diffuse.inputs["Color"].default_value)[:3]
        if not np.allclose(rgb, [.18] * 3):
            raise ValueError("The approved unknown-area material differs from its review.")
        missing_fill = rgb[0]
    receipt = {
        "schemaVersion": 1, "body": {"id": project["catalogId"], "meanRadiusKm": {"phobos": 11.08, "deimos": 6.2}[body]},
        "geometry": {"radiusUnits": 1, "outerRadiusKm": radius, "minimumRadiusKm": distances.min(), "reliefScale": 1,
                     "axes": "+X prime meridian, +Y north, -Z east"},
        "asset": {"format": "GMMSRF01", "bytes": destination.stat().st_size, "sha256": digest(destination),
                  "vertices": nv, "triangles": nf, "reportedFaces": project["knownReflectanceFaces"]},
        "reflectance": {"reportedAreaFraction": project["knownReflectanceAreaFraction"], "missingFillLinear": missing_fill},
        "solarVisibility": visibility, "motion": motion, "review": {"blendSha256": project["sha256"]},
        "processingNote": "SBMT stereophotoclinometry shape and relative facet reflectance. The local pack preserves the reviewed triangle topology, physical coordinates and facet values.",
        "sources": [{"label": "Ernst et al. (2023)", "url": "https://doi.org/10.1186/s40623-023-01814-7"},
                    {"label": "Small Body Mapping Tool releases", "url": "https://sbmt.jhuapl.edu/shared-files/"}],
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{body}: {destination.stat().st_size} bytes, sha256 {receipt['asset']['sha256']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("body", choices=["phobos", "deimos"])
    parser.add_argument("library", type=Path)
    parser.add_argument("manifest", type=Path)
    export(**vars(parser.parse_args(sys.argv[sys.argv.index("--") + 1:])))
