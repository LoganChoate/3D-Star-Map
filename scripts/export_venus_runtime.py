"""Export the approved Venus Blender scenes and prepare the local Venera image library."""
import argparse
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_venus_globe import BOTH_GAP, CLOUD_GAP, HEIGHT_GAP, RADAR_GAP, RADIUS, radial
from export_mercury_runtime import app_vector, digest, write_rgb


CATALOG_RADIUS = 6051.8
GLOBES = {
    "surface": ("00 Venus | Magellan Surface", "Magellan global surface"),
    "clouds": ("01 Venus | Akatsuki Clouds", "Dated Akatsuki observation shell"),
}
MAGELLAN = [
    {"label":"Magellan C3-MIDR radar", "credit":"NASA Magellan and USGS Astrogeology · U.S. public domain",
     "url":"https://astrogeology.usgs.gov/search/map/venus_magellan_global_c3_mdir_mosaic_2025m"},
    {"label":"Magellan GTDR V02 elevation", "credit":"Ford, Pettengill, Liu and Quigley · U.S. public domain",
     "url":"https://astrogeology.usgs.gov/search/map/venus_magellan_global_topography_4641m"},
]
AKATSUKI = [
    {"label":"Akatsuki UVI longitude–latitude map v1.1",
     "credit":"Murakami et al. (2025), ISAS/JAXA DARTS, DOI 10.17597/isas.darts/vco-00016",
     "processing":"365 nm observation screened by incidence and emission angle, longitude and latitude reordered, contrast stretched and displayed in false color.",
     "url":"https://darts.isas.jaxa.jp/doi/vco/vco-00016.html"},
    {"label":"Creative Commons Attribution 4.0", "url":"https://creativecommons.org/licenses/by/4.0/"},
]


def texture(name, channels, stride=1):
    image = bpy.data.images[name]
    if not image.packed_file:
        raise ValueError(f"Expected packed texture {name}")
    image.colorspace_settings.name = "Non-Color"
    width, height = image.size
    data = np.empty((height, width, 4), np.float32)
    image.pixels.foreach_get(data.ravel())
    return data[::-1][stride//2::stride, stride//2::stride, :channels].copy()


def hatch(shape):
    h, w = shape[:2]
    u = (np.arange(w, dtype=np.float32)+.5)/w
    v = 1-(np.arange(h, dtype=np.float32)+.5)/h
    # Same diagonal band orientation as the review material for missing cells.
    return (1 - np.abs(((u[None,:] + v[:,None])*24) % 2 - 1))[...,None]


def display_map(key, destination):
    if key == "surface":
        gray = texture("magellan-radar.png", 1, stride=2)
        linear = np.where(gray <= .04045, gray/12.92, ((gray+.055)/1.055)**2.4)
        result = np.repeat(linear, 3, axis=2)
        gaps = texture("magellan-gaps.png", 3, stride=2) > .5
        banding = hatch(gray.shape)
        for index, tint in enumerate((RADAR_GAP, HEIGHT_GAP, BOTH_GAP)):
            mask = gaps[:,:,index]
            result[mask] = np.array(tint[:3], np.float32)*(1+.35*banding[mask])
    else:
        measurements = texture("akatsuki-uv.png", 2)
        tone = measurements[:,:,0,None]
        violet = np.array((.058, .068, .20)) + np.array((.722, .612, .80))*tone
        missing = np.array(CLOUD_GAP[:3]) + np.array((.027, .033, .039))*hatch(tone.shape)
        result = np.where(measurements[:,:,1,None] > .5, violet, missing)
    write_rgb(destination, result)
    return list(result.shape[1::-1])


def write_json(destination, obj):
    destination.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n", encoding="utf-8", newline="\n")


def properties(asset):
    with asset.open("rb") as stream:
        magic, version, size, length, chunk = struct.unpack("<5I", stream.read(20))
        data = json.loads(stream.read(length))
    if ((magic,version,chunk)!=(0x46546c67,2,0x4e4f534a) or size!=asset.stat().st_size
            or any("uri" in item for item in data["buffers"]+data["images"]) or len(data["images"])!=1):
        raise ValueError(f"{asset.name} must be a self-contained globe and image")
    primitives = [primitive for mesh in data["meshes"] for primitive in mesh["primitives"]]
    if len(primitives) != 1:
        raise ValueError(f"{asset.name} contains more than one mesh primitive")
    triangles = data["accessors"][primitives[0]["indices"]]["count"]//3
    return {"bytes":size,"sha256":digest(asset),"triangles":triangles}


def globe(key, output, scratch, receipt):
    scene_name, globe_name = GLOBES[key]
    scene = bpy.context.window.scene = bpy.data.scenes[scene_name]
    scene.frame_set(1)
    display = scratch/f"{key}.png"
    width, height = display_map(key,display)
    surface = scene.objects[globe_name]
    camera = scene.camera
    # The review camera has no parent. Its stored rotation is authoritative even
    # when Blender has not evaluated the other scene's world matrix yet.
    back = camera.rotation_euler.to_quaternion() @ Vector((0,0,1))
    expected_view = (-53,11) if key=="surface" else receipt["inputs"]["cloud"]["subSpacecraftEastNorth"]
    if back.dot(radial(*expected_view,1)) < .99999:
        raise ValueError(f"{scene_name} does not open at the reviewed longitude and latitude")
    surface.parent = None
    surface.scale = (1/RADIUS,)*3
    material = bpy.data.materials.new(f"Venus {key} runtime texture")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = 1
    shader.inputs["Specular IOR Level"].default_value = 0
    image = tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(display),check_existing=False)
    tree.links.new(image.outputs["Color"],shader.inputs["Base Color"])
    output_node = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(shader.outputs[0],output_node.inputs["Surface"])
    surface.material_slots[0].link = "OBJECT"
    surface.material_slots[0].material = material
    bpy.ops.object.select_all(action="DESELECT")
    surface.select_set(True)
    bpy.context.view_layer.objects.active = surface
    asset = output/f"{key}.glb"
    bpy.ops.export_scene.gltf(filepath=str(asset),export_format="GLB",use_selection=True,use_active_scene=True,
                             export_cameras=False,export_lights=False,export_animations=False,export_extras=False)
    light = next((obj for obj in scene.objects if obj.type=="LIGHT"),None)
    receipt_inputs = receipt["inputs"]
    coverage = receipt_inputs["surfaceSharedAreaFraction" if key=="surface" else "cloudAreaFraction"]
    report = {
        "schemaVersion":1,"view":key,"body":{"id":"solar:venus","meanRadiusKm":CATALOG_RADIUS},
        "geometry":{"radiusUnits":1 if key=="surface" else 1+70/RADIUS,
                    "referenceRadiusKm":RADIUS,"metersPerUnit":RADIUS*1000,"reliefScale":1},
        "asset":properties(asset),"textures":{"color":{"width":width,"height":height}},
        "motion":{"openingDirection":app_vector(back),"periodSeconds":scene.frame_end/scene.render.fps,
                  "lightDirection":app_vector(light.rotation_euler.to_quaternion()@Vector((0,0,1))) if light else None},
        "coverageFraction":coverage,"review":{"blendSha256":receipt["desktop"]["blendSha256"],"sourceScene":scene_name},
        "processingNote":("Hatched color bands mark missing radar, elevation or both. Heights use the 6,051 km mapping sphere where samples are unavailable."
                          if key=="surface" else "Slate hatching marks unobserved or screened-out cells. The display uses one dated ultraviolet observation."),
        "sources":MAGELLAN if key=="surface" else AKATSUKI,
    }
    if key == "clouds":
        report["observationUtc"] = receipt_inputs["cloud"]["observationUtc"]
        report["geometry"]["cloudAltitudeKm"] = 70
    write_json(output/f"{key}.json",report)
    print(key, report["asset"], flush=True)


def landing_sites(output, local_library, receipt):
    records = []
    for record in receipt["inputs"]["landers"]:
        number = record["number"]
        key = f"venera-{number}"
        packed = bpy.data.images[record["asset"]].packed_file.data
        file = local_library/f"{key}.panorama"
        file.write_bytes(packed)
        sha256 = digest(file)
        if sha256 != receipt["verification"]["packedImages"][record["asset"]]:
            raise ValueError(f"Venera {number} panorama differs from the approved scan")
        scene = bpy.context.window.scene = bpy.data.scenes[f"{number-11:02d} Venera {number} | Landing Site"]
        locator = scene.objects.get("Approximate landing-site locator")
        if not locator:
            locator = next(obj for obj in scene.objects if obj.name.startswith("Approximate landing-site locator"))
        for obj in scene.camera.children:
            obj.hide_render = obj != locator
        locator.location.x = locator.location.y = 0
        scene.camera.data.ortho_scale = 5620
        scene.render.resolution_x = scene.render.resolution_y = 320
        scene.render.filepath = str(output/f"{key}-locator.png")
        bpy.ops.render.render(write_still=True,scene=scene.name)
        records.append({field: record[field] for field in ("number","date","east","north","archiveUrl","scan","dimensions")} |
                       {"id":f"venus:{key}","file":file.name,"asset":{"sha256":sha256,"bytes":len(packed)},
                        "locator":f"{key}-locator.png","originalScanSha256":record["sha256"]})
    write_json(output/"landing-sites.json",records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("local_library",type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    receipt = json.loads(args.receipt.read_bytes())
    if digest(Path(bpy.data.filepath)) != receipt["desktop"]["blendSha256"]:
        raise ValueError("Open the approved Venus master")
    output, local_library = args.output.resolve(), args.local_library.resolve()
    output.mkdir(parents=True,exist_ok=True)
    local_library.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        for key in GLOBES:
            globe(key,output,Path(temporary),receipt)
        landing_sites(output,local_library,receipt)
