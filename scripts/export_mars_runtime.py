"""Blender 4.4+ exporter for the user-approved Mars scenes.

Open the approved .blend in a background Blender process and pass the 8K
Viking LA derivative, the verified motion receipt and the output directory
after `--`. The source .blend is read only.
"""

import argparse
import hashlib
import json
import math
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import bpy
import numpy as np


def sha256(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resize_viking(source, destination):
    # Average the four source texels in linear light and flatten the same
    # unobserved-pixel fill as the approved Blender shader.
    image = bpy.data.images.load(str(source.resolve()), check_existing=False)
    width, height = image.size
    assert (width, height) == (8192, 4096)
    original = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(original)
    values = original.reshape(height, width, 4)
    # PNG image pixels exposed by Blender are normalized encoded bytes.
    samples = values[..., 0]
    linear = np.where(samples <= .04045, samples / 12.92, ((samples + .055) / 1.055) ** 2.4)
    alpha = values[..., 3]
    composite = linear * alpha + .19 * (1 - alpha)
    linear_small = composite.reshape(height // 2, 2, width // 2, 2).mean(axis=(1, 3))
    encoded = np.where(linear_small <= .0031308, linear_small * 12.92, 1.055 * linear_small ** (1 / 2.4) - .055)
    # Write a compact, lossless 8-bit grayscale PNG in standard row order.
    grayscale = np.rint(encoded * 255).astype(np.uint8)[::-1]

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width // 2, height // 2, 8, 0, 0, 0, 0)
    rows = b"".join(b"\x00" + row.tobytes() for row in grayscale)
    destination.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    bpy.data.images.remove(image)


def app_axes(vector):
    x, y, z = vector
    return [x, z, -y]


def export(args):
    approval = json.loads(args.motion.read_text(encoding="utf-8"))
    assert approval["status"] == "passed" and sha256(Path(bpy.data.filepath)) == approval["blendSha256"]
    assert sha256(args.viking) == approval["packedVikingSha256"]
    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output / "mars.glb"

    scenes = [bpy.data.scenes[clip["sceneAudit"]["scene"]] for clip in approval["clips"]]
    bpy.context.window.scene = scenes[0]
    surface, = [obj for obj in scenes[0].objects if obj.type == "MESH"]
    assert surface in list(scenes[1].objects)
    historical, survey = approval["clips"]
    assert historical["sceneAudit"]["moving"] == "camera" and survey["sceneAudit"]["moving"] == "sun"
    period = historical["durationSeconds"]
    assert period == survey["durationSeconds"] == (scenes[0].frame_end / scenes[0].render.fps)
    assert all(scene.camera.data.type == "ORTHO" for scene in scenes)
    assert math.isclose(scenes[0].camera.data.ortho_scale, scenes[1].camera.data.ortho_scale)
    looks = {}
    for name, clip in [("scientific", historical), ("artistic", survey)]:
        pose = clip["sceneAudit"]["frames"][0]
        looks[name] = {"camera": app_axes(pose["cameraPosition"]), "sun": app_axes(pose["directionToSun"])}

    with tempfile.TemporaryDirectory() as scratch:
        reduced = Path(scratch) / "viking-4096.png"
        resize_viking(args.viking, reduced)
        mat = bpy.data.materials.new("Viking MDIM 2.1 · grayscale")
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        material = nodes.get("Principled BSDF")
        material.inputs["Roughness"].default_value = .94
        image = nodes.new("ShaderNodeTexImage")
        image.image = bpy.data.images.load(str(reduced), check_existing=False)
        image.image.pack()
        links.new(image.outputs["Color"], material.inputs["Base Color"])
        surface.data.materials.clear()
        surface.data.materials.append(mat)
        bpy.ops.object.select_all(action="DESELECT")
        surface.select_set(True)
        bpy.context.view_layer.objects.active = surface
        bpy.ops.export_scene.gltf(filepath=str(output), export_format="GLB", use_selection=True,
                                  export_yup=True, export_animations=False, export_cameras=False,
                                  export_lights=False, export_image_format="AUTO", export_extras=False)

    with output.open("rb") as stream:
        _, _, size, length, _ = struct.unpack("<5I", stream.read(20))
        content = json.loads(stream.read(length))
    assert size == output.stat().st_size and all("uri" not in item for item in content["buffers"] + content["images"])
    primitives = [p for mesh in content["meshes"] for p in mesh["primitives"]]
    counts = content["accessors"]
    triangles = sum(counts[p["indices"]]["count"] // 3 for p in primitives)
    assert len(primitives) == 1 and len(content["images"]) == 1
    manifest = {
        "schemaVersion": 1,
        "body": {"id": "solar:mars", "meanRadiusKm": args.mean_radius_km},
        "geometry": {"radiusUnits": 1, "metersPerUnit": 3396190, "reliefScale": 1, "axes": "+X prime meridian, +Y north, −Z east"},
        "asset": {"bytes": size, "sha256": sha256(output), "triangles": triangles},
        "textures": {"color": {"width": 4096, "height": 2048, "type": "Observation-derived grayscale Viking mosaic"}},
        "review": {"blendSha256": approval["blendSha256"], "motionReceiptSha256": sha256(args.motion)},
        "motion": {"historicalEpochTdbJd": approval["historicalEpochTdbJd"], "periodSeconds": period,
                   "orthographicSpan": scenes[0].camera.data.ortho_scale, **looks},
        "processingNote": "Calibrated Viking grayscale with neutral fill for unobserved pixels. The app uses a 4,096 × 2,048 texture and the reviewed MOLA radial mesh at 1× relief.",
        "sources": [
            {"label": "USGS Viking MDIM 2.1", "url": "https://astrogeology.usgs.gov/search/map/viking_mdim2_1_grayscale_global_mosaic_232m",
             "processing": "Photometrically processed grayscale source mosaic."},
            {"label": "NASA PDS MOLA Mission Experiment Gridded Data Records", "url": "https://pds-geosciences.wustl.edu/missions/mgs/megdr.html",
             "processing": "Physical radius reconstructed from MOLA elevations and the areoid."}
        ]
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--viking", type=Path, required=True)
    parser.add_argument("--motion", type=Path, required=True)
    parser.add_argument("--mean-radius-km", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    export(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]))
