"""Build the four packed Venus review scenes in Blender 4.4."""
import argparse
from hashlib import file_digest
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_caloris_review import actor, configure
from build_mercury_globe import geometry, packed_texture, radial


RADIUS = 6051.0
CLOUD_ALTITUDE = 70.0
PALE = (.76, .83, .89, 1)
MUTED = (.33, .43, .55, 1)
ACCENT = (.22, .80, .74, 1)
RADAR_GAP = (.37, .13, .052, 1)
HEIGHT_GAP = (.09, .22, .38, 1)
BOTH_GAP = (.31, .12, .30, 1)
CLOUD_GAP = (.038, .058, .086, 1)
PIN = (1, .49, .12, 1)


def emission(name, color):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    light = tree.nodes.new("ShaderNodeEmission")
    light.inputs["Color"].default_value = color
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(light.outputs[0], output.inputs["Surface"])
    return material, light


def mix(tree, factor, low, high):
    node = tree.nodes.new("ShaderNodeMixRGB")
    for index, value in enumerate((factor, low, high)):
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, node.inputs[index])
        else:
            node.inputs[index].default_value = value
    return node.outputs[0]


def hatch(tree, low, high):
    uv = tree.nodes.new("ShaderNodeTexCoord")
    wave = tree.nodes.new("ShaderNodeTexWave")
    wave.bands_direction = "DIAGONAL"
    wave.wave_profile = "TRI"
    wave.inputs["Scale"].default_value = 24
    tree.links.new(uv.outputs["UV"], wave.inputs["Vector"])
    return mix(tree, wave.outputs["Fac"], low, high)


def radar_material(directory):
    material = bpy.data.materials.new("Magellan backscatter and independent coverage masks")
    material.use_nodes = True
    tree = material.node_tree
    gray = packed_texture(tree, directory/"magellan-radar.png")
    gaps = packed_texture(tree, directory/"magellan-gaps.png", True)
    gaps.interpolation = "Closest"
    channels = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(gaps.outputs["Color"], channels.inputs["Color"])
    result = gray.outputs["Color"]
    for channel, color in zip(("Red", "Green", "Blue"), (RADAR_GAP, HEIGHT_GAP, BOTH_GAP)):
        light = tuple(min(level*1.35, 1.0) for level in color[:3]) + (1,)
        result = mix(tree, channels.outputs[channel], result, hatch(tree, color, light))
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = 1
    shader.inputs["Specular IOR Level"].default_value = 0
    shader.inputs["Emission Strength"].default_value = .72
    for pin in ("Base Color", "Emission Color"):
        tree.links.new(result, shader.inputs[pin])
    return material


def cloud_material(directory):
    material, shader = emission("365 nm UV radiance, false color and observation mask", PALE)
    tree = material.node_tree
    observed = packed_texture(tree, directory/"akatsuki-uv.png", True)
    observed.interpolation = "Closest"
    channels = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(observed.outputs["Color"], channels.inputs["Color"])
    uv = mix(tree, channels.outputs["Red"], (.058, .068, .20, 1), (.78, .68, 1, 1))
    missing = hatch(tree, CLOUD_GAP, (.065, .091, .125, 1))
    color = mix(tree, channels.outputs["Green"], missing, uv)
    tree.links.new(color, shader.inputs["Color"])
    return material


def review_scene(title, kind, lon=None, lat=None):
    scene = bpy.data.scenes.new(title)
    configure(scene, "Venus", kind)
    scene.render.resolution_x, scene.render.resolution_y = 1440, 960
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.004, .009, .017, 1)
    cam = actor(scene, "Review camera", bpy.data.cameras.new("Venus orthographic view"))
    cam.data.type, cam.data.ortho_scale = "ORTHO", 24000
    cam.data.clip_start, cam.data.clip_end = 1, 40000
    if lon is None:
        cam.location = (0, 0, 24000)
    else:
        view = radial(lon, lat, 1)
        orientation = (-view).to_track_quat("-Z", "Y")
        cam.rotation_euler = orientation.to_euler()
        cam.location = view*24000 - orientation @ Vector((4100, 0, 0))
        assert (cam.rotation_euler.to_quaternion() @ Vector((0, 0, 1))).dot(view) > .9999
    scene.camera = cam
    scene.render.image_settings.file_format = "PNG"
    return scene


def plate(scene, name, x, y, width, height, material, depth=-1700):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(0, 0, 0), (width, 0, 0), (width, height, 0), (0, height, 0)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new()
    for point, value in zip(uv.data, ((0,0), (1,0), (1,1), (0,1))):
        point.uv = value
    obj = actor(scene, name, mesh)
    obj.parent = scene.camera
    obj.location = (x, y, depth)
    mesh.materials.append(material)
    return obj


def lettering(scene, message, x, y, size, material):
    font = bpy.data.curves.new(message, "FONT")
    font.body, font.size = message, size
    obj = actor(scene, message, font)
    obj.parent = scene.camera
    obj.location = (x, y, -1600)
    font.materials.append(material)


def orbit(scene, globe):
    scene.frame_end = 720
    rig = actor(scene, "One 24-second inspection turn", None)
    globe.parent = rig
    for frame, angle in ((1, 0), (721, -math.tau)):
        rig.rotation_euler.z = angle
        rig.keyframe_insert(data_path="rotation_euler", frame=frame, index=2)
    for key in rig.animation_data.action.fcurves[0].keyframe_points:
        key.interpolation = "LINEAR"
    scene.frame_set(1)


def add_pins(scene, globe, records, material, marker_radius=85):
    for record in records:
        name = f'Venera {record["number"]} landing-site locator'
        data = bpy.data.curves.new(name, "CURVE")
        data.dimensions, data.bevel_depth, data.bevel_resolution = "3D", marker_radius*.18, 3
        center = radial(record["east"], record["north"], 1)
        east = Vector((0, 0, 1)).cross(center).normalized()
        north = center.cross(east)
        ring = data.splines.new("POLY")
        ring.points.add(47)
        ring.use_cyclic_u = True
        for point, angle in zip(ring.points, np.linspace(0, math.tau, 48, endpoint=False)):
            offset = marker_radius*(math.cos(angle)*east + math.sin(angle)*north)
            position = (center + offset/RADIUS).normalized() * (RADIUS+16)
            point.co = (*position, 1)
        data.materials.append(material)
        pin = actor(scene, name, data)
        pin.parent = globe
        pin["east"], pin["north"] = record["east"], record["north"]


def lamp(scene):
    sun = actor(scene, "Soft inspection light", bpy.data.lights.new("Soft inspection light", "SUN"))
    sun.data.energy, sun.data.angle = 1.25, math.radians(18)
    sun.rotation_euler = (-radial(-79, 40, 1)).to_track_quat("-Z", "Y").to_euler()


def globe_labels(scene, colors, surface):
    x = -10800
    def label(message, y, size=350, color="pale"):
        lettering(scene, message, x, y, size, colors[color])

    label("VENUS", 5140, 1400)
    label("MAGELLAN SURFACE" if surface else "AKATSUKI CLOUD TOPS", 4340, 510, "accent")
    plate(scene, "Heading rule", x, 3860, 6300, 20, colors["muted"])
    if surface:
        label("Radar backscatter and true-scale relief", 2900)
        label("6,051 km reference radius", 2310, 345, "muted")
        label("95.1% with both measurements", 1500, 450)
        entries = (("Radar missing", "radar"), ("Elevation missing", "height"),
                   ("Radar and elevation missing", "both"), ("Venera landing sites", "pin"))
        footer = "NASA Magellan / USGS Astrogeology"
    else:
        label("365 nm ultraviolet in false color", 2900)
        label("2016-06-16  09:17 UTC", 2310, 345, "muted")
        label("28.2% usable coverage", 1500, 450)
        entries = (("Screened out or unobserved", "cloud"),)
        label("Cloud layer at 70 km nominal altitude", -560, 326, "muted")
        label("Rotation follows one dated observation", -1100, 326, "muted")
        footer = "Murakami et al. / JAXA DARTS / CC BY 4.0"
    for i, (message, color) in enumerate(entries):
        y = 480-i*640
        plate(scene, message+" swatch", x, y, 276, 220, colors[color])
        lettering(scene, message, x+485, y-5, 343, colors["pale"])
    label("SPACE  Play / pause turntable", -4800, 340)
    label(footer, -5580, 290, "muted")


def lander_view(directory, record, shell, colors):
    number = record["number"]
    name = f"Venera {number}"
    scene = review_scene(f"{number - 11:02d} {name} | Landing Site", "ground-level archives")
    scene.frame_end = 1
    scene["archive"] = record["archiveUrl"]
    scene["presentation"] = "Archival scans and approximate locator; local review copy."
    photo, shader = emission(name+" ground-level archive scan", PALE)
    tree = photo.node_tree
    tex = packed_texture(tree, directory/record["asset"])
    tree.links.new(tex.outputs["Color"], shader.inputs["Color"])
    width, height = record["dimensions"]
    enlarge = min(15100/width, 9000/height)
    width, height = width*enlarge, height*enlarge
    plate(scene, name+" archive scan", -10800, 1050-height/2, width, height, photo)
    lettering(scene, name.upper(), -10800, 6430, 1020, colors["pale"])
    lettering(scene, "LANDING SITE  /  ARCHIVAL PANORAMAS", -10760, 5680, 396, colors["accent"])
    lettering(scene, record["scan"], -10800, -5340, 430, colors["pale"])
    lettering(scene, "Soviet Venera program / NASA NSSDCA archive", -10800, -6040, 329, colors["muted"])
    lettering(scene, "ARCHIVE ID  "+record["archive"].upper(), -10800, -6580, 285, colors["muted"])
    locator = actor(scene, "Approximate landing-site locator", shell)
    locator.parent = scene.camera
    locator.location = (7750, 1310, -4700)
    longitude, latitude = record["east"], record["north"]
    view = radial(longitude, latitude, 1)
    locator.rotation_euler = (-view).to_track_quat("-Z", "Y").inverted().to_euler()
    locator.scale = (0.42,)*3
    add_pins(scene, locator, [record], colors["pin"], marker_radius=180)
    lamp(scene)
    lettering(scene, record["date"], 5040, -2050, 535, colors["pale"])
    lettering(scene, f"{abs(latitude):g}° S   {longitude:g}° E", 5040, -2850, 430, colors["accent"])
    lettering(scene, "Approximate landing site", 5040, -3390, 329, colors["muted"])
    return scene


def build(directory, output):
    data = json.loads((directory/"preview-inputs.json").read_bytes())
    for name, digest in data["derivatives"].items():
        with (directory/name).open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Derivative changed: {name}")
    hues = {"pale": PALE, "accent": ACCENT, "muted": MUTED, "radar": RADAR_GAP,
            "height": HEIGHT_GAP, "both": BOTH_GAP, "cloud": CLOUD_GAP, "pin": PIN}
    colors = {name: emission(name+" display key", hue)[0] for name, hue in hues.items()}
    original = bpy.context.window.scene
    surface = review_scene("00 Venus | Magellan Surface", "radar and elevation", -53, 11)
    terrain, terrain_stats = geometry(np.load(directory/"elevation-meters.npy", allow_pickle=False),
                                      RADIUS, "Venus GTDR 1× global relief")
    radar = radar_material(directory)
    terrain.materials.append(radar)
    globe = actor(surface, "Magellan global surface", terrain)
    globe["reference_radius_km"] = RADIUS
    globe["relief_scale"] = 1
    surface["shared_area_fraction"] = data["surfaceSharedAreaFraction"]
    orbit(surface, globe)
    lamp(surface)
    add_pins(surface, globe, data["landers"], colors["pin"])
    globe_labels(surface, colors, True)

    lon, lat = data["cloud"]["subSpacecraftEastNorth"]
    cloud = review_scene("01 Venus | Akatsuki Clouds", "dated 365 nm cloud tops", lon, lat)
    cloud["observed_area_fraction"] = data["cloudAreaFraction"]
    cloud["observation_utc"] = data["cloud"]["observationUtc"]
    cloud_mesh, cloud_stats = geometry(np.zeros((256, 512)), RADIUS+CLOUD_ALTITUDE,
                                         "Akatsuki 70 km nominal cloud shell")
    cloud_mesh.materials.append(cloud_material(directory))
    shell = actor(cloud, "Dated Akatsuki observation shell", cloud_mesh)
    shell["nominal_altitude_km"] = CLOUD_ALTITUDE
    orbit(cloud, shell)
    globe_labels(cloud, colors, False)

    locator, _ = geometry(np.zeros((128, 256)), RADIUS, "Venera radar locator")
    locator.materials.append(radar)
    for record in data["landers"]:
        lander_view(directory, record, locator, colors)

    bpy.context.window.scene = surface
    bpy.data.scenes.remove(original)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.clip_end = 60000
                space.overlay.show_overlays = False
                space.shading.type = "MATERIAL"
                space.shading.use_scene_lights = True
                space.shading.use_scene_world = True
                space.region_3d.view_perspective = "CAMERA"
                space.region_3d.view_camera_zoom = 12

    readme = bpy.data.texts.new("Venus review | sources and controls")
    readme.write(
        "Use the upper-right scene selector for Surface, Clouds, Venera 13 and Venera 14. "
        "Press Space in the 3D view to play or pause each globe turntable.\n\n"
        "Magellan surface: USGS C3-MIDR backscatter and original GTDR V02. Elevation is at 1×. "
        "Unmeasured height falls back to the 6,051 km reference sphere where all vertex samples "
        "are missing. Rust, blue and violet identify missing radar, elevation or both.\n\n"
        "Akatsuki clouds: Murakami et al. (2025), ISAS/JAXA DARTS, CC BY 4.0. "
        "https://doi.org/10.17597/isas.darts/vco-00016 / https://creativecommons.org/licenses/by/4.0/\n"
        "June 16, 2016 at 09:17 UTC, 365 nm. This is a dated view. The motion is an inspection turn. "
        "Longitude and latitude reordered, finite positive radiance at incidence ≤85° and emission "
        "≤70° screened in, stretches applied to the 1st–99th percentile, and displayed in violet. "
        "The 70 km shell follows the archive's assumed altitude. Hatched slate marks missing coverage.\n\n"
        "Venera: separate archive camera scans from the Soviet Venera program, via NASA NSSDCA. "
        "The archive lists third-party imagery terms. The scans are packed for the local review. "
        "Scene properties link to each NASA archive entry. Globe markers indicate approximate landing sites.\n"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        staged = Path(directory)/output.name
        bpy.ops.wm.save_as_mainfile(filepath=str(staged), compress=True)
        staged.replace(output)
    print(json.dumps({"terrain": terrain_stats, "cloudShell": cloud_stats}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("derivatives", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    build(args.derivatives.resolve(), args.output.resolve())
