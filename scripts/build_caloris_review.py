"""Build the offline Caloris regional review with Blender 4.4."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import zlib

import bpy
from mathutils import Vector
import numpy as np

DOCS = Path(__file__).resolve().parents[1] / "docs"
RADIUS = 2439.4
REGIONS = {"rim": (171, 179, 40, 48), "interior": (167, 175, 28, 36)}


def checked(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Changed source file {path}")
    array = np.load(path, allow_pickle=False)
    if not np.isfinite(array).all():
        raise ValueError(f"Missing measurements in {path}")
    return array


def grayscale_png(path, array, low, high):
    samples = np.rint(65535 * np.clip((array - low) / (high - low), 0, 1)).astype(">u2")
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">2I5B", samples.shape[1], samples.shape[0], 16, 0, 0, 0, 0)
    rows = b"".join(b"\x00" + row.tobytes() for row in samples)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(rows, 4)) + chunk(b"IEND", b""))


def terrain(region, heights):
    west, east, south, north = REGIONS[region]
    n = 512
    lat = np.radians(north - (np.arange(n) + .5) / 64)[:, None]
    delta = np.radians(west + (np.arange(n) + .5) / 64 - (west + east) / 2)[None, :]
    phi = math.radians((south + north) / 2)
    radius = RADIUS + heights.astype(np.float64) / 1000
    equat = radius * np.cos(lat)
    x = equat * np.sin(delta)
    y = radius * np.sin(lat) * math.cos(phi) - equat * np.cos(delta) * math.sin(phi)
    z = radius * np.sin(lat) * math.sin(phi) + equat * np.cos(delta) * math.cos(phi) - RADIUS
    co = np.stack((x, y, z), axis=-1).astype(np.float32)
    base = np.arange(n*n, dtype=np.int32).reshape(n,n)[:-1,:-1]
    faces = np.stack((base, base+n, base+n+1, base+1), axis=-1).reshape(-1,4)
    mesh = bpy.data.meshes.new("Caloris measured grid / " + region)
    mesh.vertices.add(n*n)
    mesh.vertices.foreach_set("co", co.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(len(faces),dtype=np.int32)*4)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces),dtype=bool))
    mesh.update(calc_edges=True)
    idx = faces.ravel()
    uv = np.column_stack(((idx % n + .5)/n, 1 - (idx // n + .5)/n)).astype(np.float32)
    mesh.uv_layers.new(name="Mercury east and north").data.foreach_set("uv", uv.ravel())
    return mesh


def reflectance(path, region, low, high):
    image = bpy.data.images.load(str(path))
    image.name = "MESSENGER LOI / " + region
    image.colorspace_settings.name = "Non-Color"
    image.pack()
    image["stretch_if_low_high"] = [float(low), float(high)]
    mat = bpy.data.materials.new("Packed LOI / " + region)
    mat.use_nodes = True
    tree = mat.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "EXTEND"
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Specular IOR Level"].default_value = 0
    shader.inputs["Roughness"].default_value = 1
    tree.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(tex.outputs["Color"], shader.inputs["Emission Color"])
    shader.inputs["Emission Strength"].default_value = .27
    return mat


def actor(scene, name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def configure(scene, region, mode):
    scene["region"], scene["display"] = region, mode
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 8
    scene.render.resolution_x, scene.render.resolution_y = 960, 640
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, 240
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1000
    scene.unit_settings.length_unit = "KILOMETERS"
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("Review background / " + scene.name)
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.013,.019,.028,1)


def camera(scene, target, offset, width, rig=None):
    cam = actor(scene, "Review camera", bpy.data.cameras.new("Regional optics"))
    if rig:
        cam.parent = rig
        cam.location = offset
    else:
        cam.location = Vector(target) + Vector(offset)
    cam.rotation_euler = (-Vector(offset)).to_track_quat("-Z","Y").to_euler()
    cam.data.type, cam.data.ortho_scale = "ORTHO", width
    cam.data.clip_end = 2500
    scene.camera = cam
    return cam


def motion(rig, degrees):
    for frame, angle in [(1,0),(61,degrees),(121,0),(181,-degrees),(241,0)]:
        rig.rotation_euler.z = math.radians(angle)
        rig.keyframe_insert(data_path="rotation_euler", frame=frame, index=2)
    for point in rig.animation_data.action.fcurves[0].keyframe_points:
        point.handle_left_type = point.handle_right_type = "AUTO_CLAMPED"
    rig.animation_data.action.fcurves[0].update()


def landscape(scene, region, mesh, material, clay):
    configure(scene, region, "elevation" if clay else "reflectance")
    surface = actor(scene, "Measured Mercury surface / " + region, mesh)
    surface["region"] = region
    surface["reference_radius_km"] = RADIUS
    surface["bounds_west_east_south_north"] = tuple(REGIONS[region])
    if not mesh.materials:
        mesh.materials.append(material)
    surface.material_slots[0].link = "OBJECT"
    surface.material_slots[0].material = material
    rig = actor(scene, "Survey light motion" if clay else "Slow camera orbit", None)
    target = (20,27,-.8) if region == "rim" else (0,0,-1)
    if not clay:
        rig.location = target
    camera(scene, target, (45,-355,320), 353 if region == "rim" else 390,
           None if clay else rig)
    lamp = actor(scene, "Movable survey sun" if clay else "Soft fill sun",
                 bpy.data.lights.new("Surface illumination", "SUN"))
    lamp.data.energy = 2.3 if clay else 1.35
    lamp.data.angle = math.radians(8 if clay else 20)
    lamp.data.use_shadow = clay
    lamp.rotation_euler = (-Vector((-.8,-.36,.38 if clay else 1.6))).to_track_quat("-Z","Y").to_euler()
    if clay:
        lamp.parent = rig
    motion(rig, 65 if clay else 14)
    scene.frame_set(1)


def locator():
    scene = bpy.data.scenes.new("05 Caloris locator")
    configure(scene, "", "locator")
    img = bpy.data.images.load(str(DOCS / "phase7-caloris-comparison.png"))
    img.name = "IAU footprint locator and MESSENGER comparison"
    img.pack()
    width = 2 * img.size[0] / img.size[1]
    mesh = bpy.data.meshes.new("Basin locator panel")
    mesh.from_pydata([(-width/2,-1,0),(width/2,-1,0),(width/2,1,0),(-width/2,1,0)],[],[(0,1,2,3)])
    mesh.uv_layers.new().data.foreach_set("uv",np.array([0,0,1,0,1,1,0,1],dtype=np.float32))
    actor(scene, "Measured windows in their basin context", mesh)
    mat = bpy.data.materials.new("Caloris science plate")
    mesh.materials.append(mat)
    mat.use_nodes = True
    links, nodes = mat.node_tree.links, mat.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    em = nodes.new("ShaderNodeEmission")
    links.new(tex.outputs["Color"],em.inputs["Color"])
    links.new(em.outputs[0],nodes.get("Material Output").inputs["Surface"])
    scene.render.resolution_x, scene.render.resolution_y = img.size
    camera(scene, (0,0,0), (0,0,3), width*1.005).rotation_euler = (0,0,0)


def main(source, output):
    source, output = source.resolve(), output.resolve()
    imagery = json.loads((DOCS/"phase7-caloris-imagery.json").read_bytes())["windows"]
    dem = json.loads((DOCS/"phase7-caloris-elevation.json").read_bytes())["windows"]
    photos, heights = {}, {}
    for name in REGIONS:
        pic, alt = imagery[name]["LOI"], dem["east-"+name]
        photos[name] = checked(source/"imagery"/pic["array"],pic["npySha256"])
        heights[name] = checked(source/"dem"/alt["metersFilename"],alt["metersNpySha256"])
        if photos[name].shape != (2048,2048) or heights[name].shape != (512,512):
            raise ValueError("Unexpected measured grid shape")
    low, high = np.percentile(np.concatenate([photos[k].ravel() for k in REGIONS]),[.5,99.5])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    initial = bpy.context.scene
    initial.name = "01 Caloris Rim and Ailey"
    clay = bpy.data.materials.new("Neutral measured terrain")
    clay.diffuse_color = (.33,.33,.33,1)
    clay.use_nodes = True
    shader = clay.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (.33,.33,.33,1)
    shader.inputs["Roughness"].default_value = 1
    output.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        for name in REGIONS:
            path = Path(temporary) / ("loi-"+name+".png")
            grayscale_png(path, photos[name], low, high)
            mesh = terrain(name, heights[name])
            mat = reflectance(path, name, low, high)
            scene = initial if name == "rim" else bpy.data.scenes.new("02 Eastern Basin Interior")
            landscape(scene, name, mesh, mat, False)
            scene = bpy.data.scenes.new("03 Rim - terrain light" if name == "rim" else "04 Interior - terrain light")
            landscape(scene, name, mesh, clay, True)
        locator()
        text = bpy.data.texts.new("Read me - Mercury Caloris")
        text.write("01/02: calibrated low-incidence MESSENGER 750 nm brightness, common display stretch. Space plays a slow camera orbit. 03/04: 1x surveyed terrain with adjustable lighting. 05: map locator and source comparison.\nMercury radius 2439.4 km; local east, north, up; one unit = one kilometer. Both map grids use their observed sample centers. Relative alignment at individual crater walls remains uncertain.\nImagery: Applied Coherent Technology / NASA MESSENGER / JHUAPL / ASU / Carnegie. Terrain: K. J. Becker et al. / USGS.\n")
        bpy.context.window.scene = initial
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type == "VIEW_3D":
                    space = area.spaces.active
                    space.clip_end = 5000
                    space.overlay.show_overlays = False
                    space.shading.type = "MATERIAL"
                    space.shading.use_scene_world = space.shading.use_scene_lights = True
                    space.region_3d.view_perspective = "CAMERA"
                    space.region_3d.view_camera_zoom = 9
        staged = Path(temporary) / output.name
        bpy.ops.wm.save_as_mainfile(filepath=str(staged), compress=True)
        staged.replace(output)
        print(f"Saved {output}",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    main(**vars(parser.parse_args(sys.argv[sys.argv.index("--")+1:])))
