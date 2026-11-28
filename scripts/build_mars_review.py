"""Build the solo Blender Mars review from verified local raster derivatives."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np


SEGMENTS = 512
RINGS = 256
FRAMES = 240


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def mesh_from_radius(radius_m, reference_m):
    # The 4096x2048 input records centers in north-to-south row order.
    north, south = float(radius_m[0].mean()), float(radius_m[-1].mean())
    ys = radius_m.shape[0] - 1
    xs = radius_m.shape[1]
    u, v = np.meshgrid(np.arange(SEGMENTS) / SEGMENTS, np.arange(1, RINGS) / RINGS)
    longitude, latitude = (u - .5) * 2 * np.pi, (v - .5) * np.pi
    x, y = u * xs - .5, np.clip((1 - v) * (ys + 1) - .5, 0, ys)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    ax, ay = x - x0, y - y0
    x0 %= xs
    x1 = (x0 + 1) % xs
    y1 = np.minimum(y0 + 1, ys)
    values = ((radius_m[y0, x0] * (1 - ax) + radius_m[y0, x1] * ax) * (1 - ay)
              + (radius_m[y1, x0] * (1 - ax) + radius_m[y1, x1] * ax) * ay) / reference_m
    xyz = np.stack((values * np.cos(latitude) * np.cos(longitude),
                    values * np.cos(latitude) * np.sin(longitude),
                    values * np.sin(latitude)), -1).reshape(-1, 3)
    xyz = np.vstack(((0, 0, -south / reference_m), xyz, (0, 0, north / reference_m)))
    faces, uv = [], []
    pole = len(xyz) - 1

    def index(row, col):
        return 1 + (row - 1) * SEGMENTS + col % SEGMENTS

    for j in range(RINGS):
        v0, v1 = j / RINGS, (j + 1) / RINGS
        for i in range(SEGMENTS):
            u0, u1 = i / SEGMENTS, (i + 1) / SEGMENTS
            if j == 0:
                faces.append((0, index(1, i + 1), index(1, i)))
                uv.extend((((u0 + u1) / 2, v0), (u1, v1), (u0, v1)))
            elif j == RINGS - 1:
                faces.append((index(j, i), index(j, i + 1), pole))
                uv.extend(((u0, v0), (u1, v0), ((u0 + u1) / 2, v1)))
            else:
                faces.append((index(j, i), index(j, i + 1), index(j + 1, i + 1), index(j + 1, i)))
                uv.extend(((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
    mesh = bpy.data.meshes.new("Mars · MOLA radial relief")
    mesh.from_pydata(xyz.tolist(), [], faces)
    mesh.update(calc_edges=True)
    mesh.uv_layers.new(name="Longitude and latitude").data.foreach_set("uv", np.asarray(uv, dtype=np.float32).ravel())
    for poly in mesh.polygons:
        poly.use_smooth = True
        if poly.normal.dot(poly.center) <= 0:
            raise ValueError("Mars mesh contains an inward face.")
    # Two edge uses everywhere, including the longitude seam and the poles.
    edge_counts = {}
    for face in mesh.polygons:
        for key in face.edge_keys:
            edge_counts[key] = edge_counts.get(key, 0) + 1
    if set(edge_counts.values()) != {2}:
        raise ValueError("Mars mesh isn't closed.")
    return mesh


def material(file):
    mat = bpy.data.materials.new("Mars · Viking calibrated grayscale")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = bpy.data.images.load(str(file.resolve()))
    texture.image.pack()
    texture.label = "USGS Viking MDIM 2.1 photometrically processed grayscale"
    texture.extension = "REPEAT"
    texture.location = (-550, 0)
    fallback = nodes.new("ShaderNodeMixRGB")
    fallback.label = "Neutral unobserved cells"
    fallback.inputs[1].default_value = (.19, .19, .19, 1)
    fallback.location = (-310, 0)
    links.new(texture.outputs["Alpha"], fallback.inputs[0])
    links.new(texture.outputs["Color"], fallback.inputs[2])
    principled = nodes.get("Principled BSDF")
    principled.inputs["Roughness"].default_value = .94
    principled.inputs["Specular IOR Level"].default_value = .14
    links.new(fallback.outputs["Color"], principled.inputs["Base Color"])
    return mat


def actor(scene, name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def sweep(rig):
    for at, angle in ((1, 0), (FRAMES + 1, 2 * math.pi)):
        rig.rotation_euler.z = angle
        rig.keyframe_insert(data_path="rotation_euler", frame=at, index=2)
    for curve in rig.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
        curve.update()


def configure(scene, surface, sun_direction, *, survey):
    if bpy.context.window:
        bpy.context.window.scene = scene
    scene.collection.objects.link(surface)
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, FRAMES
    scene.view_settings.view_transform = "AgX"
    scene.world = bpy.data.worlds.new(scene.name)
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.008, .009, .012, 1)

    camera = actor(scene, "Inspection camera", bpy.data.cameras.new("Inspection optics"))
    camera.data.type, camera.data.ortho_scale = "ORTHO", 2.29
    initial = Vector((-.58, -.77, .31)) if survey else (Vector(sun_direction) + Vector((-.26, -.54, .45))).normalized()
    camera.location = initial.normalized() * 5
    camera.rotation_euler = (-camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    light = actor(scene, "Solar light", bpy.data.lights.new("Solar illumination", "SUN"))
    light.data.energy = 2.25
    light.data.angle = math.radians(.35)
    direction = Vector((-.91, -.43, .27)) if survey else Vector(sun_direction)
    light.rotation_euler = (-direction.normalized()).to_track_quat("-Z", "Y").to_euler()
    rig = actor(scene, "Survey light sweep" if survey else "Inspection turntable", None)
    if survey:
        light.parent = rig
    else:
        camera.parent = rig
    sweep(rig)
    scene["lighting"] = ("Illustrative survey sweep" if survey else "Sun direction fixed at the validated historical Mars sample")
    scene["animation"] = "Eight-second inspection. No time propagation."
    scene.frame_set(1)


def render(scene, path):
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(path.resolve())
    bpy.ops.render.render(write_still=True, scene=scene.name)
    image = bpy.data.images.load(str(path.resolve()))
    array = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(array)
    light_pixels = float(np.mean(array.reshape(-1, 4)[:, :3].max(-1) > .12))
    bpy.data.images.remove(image)
    if not .08 < light_pixels < .9:
        raise ValueError(f"Unexpected proof render exposure: {path.name} {light_pixels}")
    return {"file": path.name, "sha256": digest(path), "brightPixelFraction": light_pixels}


def build(inputs, frame_path, output, proof_dir):
    frames = json.loads(frame_path.read_bytes())
    inputs_receipt = json.loads((inputs / "manifest.json").read_bytes())
    if frames["status"] != "passed" or inputs_receipt["status"] != "passed":
        raise ValueError("The Mars frame and raster gates must pass before asset generation.")
    if inputs_receipt["frameReceiptSha256"] != digest(frame_path):
        raise ValueError("Raster sources were registered with a different frame receipt.")
    for name in ("viking-8192.png", "mars-radius-m.npy"):
        if digest(inputs / name) != inputs_receipt["files"][name]["sha256"]:
            raise ValueError(f"The derivative no longer matches its receipt: {name}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    reference_m = inputs_receipt["registration"]["radiusUnitsPerBlenderUnitM"]
    mesh = mesh_from_radius(np.load(inputs / "mars-radius-m.npy", allow_pickle=False), reference_m)
    mesh.materials.append(material(inputs / "viking-8192.png"))
    surface = bpy.data.objects.new("Mars · USGS Viking and MOLA", mesh)
    surface["catalog_id"] = "solar:mars"
    surface["registration"] = "+X prime meridian, +Y east, +Z north"
    surface["radius_m_per_unit"] = reference_m
    surface["epoch_tdb_jd"] = frames["julianDateTdb"]
    science = bpy.context.scene
    science.name = "01 Mars · historical sunlight and turntable"
    survey = bpy.data.scenes.new("02 Mars · illustrative survey light")
    configure(science, surface, frames["sunDirectionBodyFixed"], survey=False)
    configure(survey, surface, frames["sunDirectionBodyFixed"], survey=True)
    proof_dir.mkdir(parents=True, exist_ok=True)
    previews = [render(science, proof_dir / "mars-historical-sunlight.png"),
                render(survey, proof_dir / "mars-survey-light.png")]
    survey.frame_set(46)
    previews.append(render(survey, proof_dir / "mars-survey-relief.png"))
    survey.frame_set(1)
    if bpy.context.window:
        bpy.context.window.scene = science
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.shading.type = "RENDERED"
                area.spaces.active.overlay.show_overlays = False
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output.resolve()), compress=True)
    result = {"status": "ready-for-visual-review", "catalogId": "solar:mars", "blender": bpy.app.version_string,
              "vertices": len(mesh.vertices), "faces": len(mesh.polygons), "closedMesh": True,
              "historicalEpochTdbJd": frames["julianDateTdb"], "scenes": [science.name, survey.name],
              "animationFrames": FRAMES, "fps": 30, "file": output.name, "bytes": output.stat().st_size,
              "sha256": digest(output), "inputManifestSha256": digest(inputs / "manifest.json"), "previews": previews}
    (proof_dir / "mars-blender-review.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("inputs", "frame_path", "output", "proof_dir"):
        parser.add_argument(field, type=Path)
    build(**vars(parser.parse_args(sys.argv[sys.argv.index("--") + 1:])))
