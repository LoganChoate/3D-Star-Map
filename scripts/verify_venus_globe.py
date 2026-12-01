"""Reopen the saved preview, validate its data and render all four scenes."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np


def inspect_globe(obj, radius, expected_vertices):
    mesh = obj.data
    assert len(mesh.vertices) == expected_vertices
    assert len(mesh.vertices) - len(mesh.edges) + len(mesh.polygons) == 2
    n = len(mesh.loops)
    edges, corners = np.empty(n, np.int32), np.empty(n, np.int32)
    mesh.loops.foreach_get("edge_index", edges)
    mesh.loops.foreach_get("vertex_index", corners)
    assert np.all(np.bincount(edges, minlength=len(mesh.edges)) == 2)
    uvs = np.empty(n*2, np.float32)
    mesh.uv_layers.active.data.foreach_get("uv", uvs)
    assert uvs.min() == 0 and uvs.max() == 1
    # A face at the geographic seam spans one local longitude interval.
    uv = uvs.reshape(-1, 2)
    assert np.ptp(uv[:4, 0]) < .01
    uv_seam = uv[(int(math.sqrt(2*len(mesh.polygons)))-1)*4:][:4, 0]
    assert np.ptp(uv_seam) < .01 and uv_seam.max() == 1

    coords = np.empty(expected_vertices*3, np.float32)
    mesh.vertices.foreach_get("co", coords)
    coords = coords.reshape(-1, 3).astype(np.float64)
    heights = (np.linalg.norm(coords, axis=1) - radius)*1000
    assert heights.max() < 12000 and heights.min() > -3100
    return coords, {"vertices": expected_vertices, "faces": len(mesh.polygons),
                    "boundaryOrNonmanifoldEdges": 0, "uvSeamVerified": True,
                    "minMaxVertexHeightM": [float(heights.min()), float(heights.max())]}


def verify(inputs, output):
    output.mkdir(parents=True, exist_ok=True)
    reference = json.loads(inputs.read_bytes())
    expected = ["00 Venus | Magellan Surface", "01 Venus | Akatsuki Clouds",
                "02 Venera 13 | Landing Site", "03 Venera 14 | Landing Site"]
    assert sorted(bpy.data.scenes.keys()) == expected
    assert bpy.context.window.scene.name == expected[0]
    viewport = next(a for a in bpy.context.window.screen.areas if a.type == "VIEW_3D").spaces.active
    assert viewport.shading.type == "MATERIAL" and viewport.region_3d.view_perspective == "CAMERA"
    packed = {}
    for asset in bpy.data.images:
        if asset.source == "FILE" and asset.users:
            assert asset.packed_file and min(asset.size) > 0
            packed[asset.name] = sha256(asset.packed_file.data).hexdigest()
    expected_textures = {name: h for name, h in reference["derivatives"].items() if name.endswith(".png")}
    assert packed == expected_textures
    terrain = bpy.data.objects["Magellan global surface"]
    cloud_obj = bpy.data.objects["Dated Akatsuki observation shell"]
    coords, surface = inspect_globe(terrain, 6051, 523266)
    _, shell = inspect_globe(cloud_obj, 6121, 32514)
    assert abs(shell["minMaxVertexHeightM"][0]) < 1 and abs(shell["minMaxVertexHeightM"][1]) < 1
    # Check the displayed terrain independently against neighboring gridded heights.
    gridded = np.load(inputs.parent/"elevation-meters.npy", allow_pickle=False)
    samples = {}
    for lon, lat in ((-180, 0), (0, 0), (75.5, 12.5), (-49.75, -13), (-56, -7.5)):
        row, col = round((90-lat)*512/180), round((lon+180)*1024/360) % 1024
        samples_m = gridded[2*row-1:2*row+1, [2*col-1, 2*col]]
        expected_height = float(np.nanmean(samples_m)) if np.isfinite(samples_m).any() else 0.
        actual_height = (np.linalg.norm(coords[(row-1)*1024+col])-6051)*1000
        assert abs(actual_height-expected_height) < 1
        samples[f"{lon},{lat}"] = round(float(actual_height), 3)
    for record in reference["landers"]:
        sc = bpy.data.scenes[expected[record["number"]-11]]
        sc.view_layers[0].update()
        pin = next(o for o in sc.objects if o.name.startswith(f'Venera {record["number"]} landing'))
        center = Vector((0, 0, 1))
        world = pin.matrix_world
        mean = sum((world @ Vector(p.co[:3]) for p in pin.data.splines[0].points), Vector())/48
        assert (mean - (world @ Vector())).normalized().dot(center) > .9999
        assert sc["archive"] == record["archiveUrl"]

    views = ((expected[0], 1, "venus-magellan-surface"),
             (expected[0], 240, "venus-magellan-gap-check"),
             (expected[1], 1, "venus-akatsuki-clouds"),
             (expected[1], 361, "venus-akatsuki-unobserved-side"),
             (expected[2], 1, "venera-13-local"),
             (expected[3], 1, "venera-14-local"))
    for name, obj in zip(expected, (terrain, cloud_obj)):
        scene = bpy.data.scenes[name]
        bpy.context.window.scene = scene
        for frame, angle in ((1, 0), (181, -math.pi/2), (361, -math.pi), (721, -math.tau)):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            rig = obj.parent.evaluated_get(bpy.context.evaluated_depsgraph_get())
            assert abs(rig.rotation_euler.z - angle) < 1e-5, f"{name} at frame {frame}"
    renders = []
    for name, frame, title in views:
        scene = bpy.data.scenes[name]
        bpy.context.window.scene = scene
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        scene.render.filepath = str(output/(title+".png"))
        assert bpy.ops.render.render(write_still=True, scene=name) == {"FINISHED"}
        assert Path(scene.render.filepath).stat().st_size > 10000
        renders.append({"scene": name, "frame": frame, "file": title+".png",
                        "localReviewOnly": scene.frame_end == 1})
    result = {"blenderVersion": bpy.app.version_string, "offlineMode": not bpy.app.online_access,
              "scenes": expected,
              "openScene": expected[0], "packedImages": packed,
              "terrain": {**surface, "verifiedHeightSamplesM": samples}, "cloudShell": shell,
              "turntableSeconds": 24, "renders": renders, "status": "verified for user review"}
    (output/"blender-verification.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    verify(args.inputs.resolve(), args.output.resolve())
