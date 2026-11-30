"""Export the approved Mercury globe and Caloris patches as separate local GLBs."""
import argparse
from hashlib import file_digest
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

RADIUS = 2439.4
DOCS = Path(__file__).resolve().parents[1] / "docs"
VIEWS = {
    "globe": ("00 Mercury Globe", None, None),
    "rim": ("01 Caloris Rim and Ailey", "03 Rim - terrain light", [171, 179, 40, 48]),
    "interior": ("02 Eastern Basin Interior", "04 Interior - terrain light", [167, 175, 28, 36]),
}
SOURCES = [
    {"label": "USGS MESSENGER low-incidence mosaic",
     "url": "https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m",
     "credit": "Applied Coherent Technology, NASA MESSENGER, Johns Hopkins Applied Physics Laboratory, Arizona State University and Carnegie Institution for Science."},
    {"label": "USGS V02 elevation model",
     "url": "https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m",
     "credit": "Kris J. Becker and colleagues, USGS Astrogeology and MESSENGER collaborators."},
]


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def pixels(image):
    width, height = image.size
    values = np.empty(width*height*4,dtype=np.float32)
    image.pixels.foreach_get(values)
    return values.reshape(height,width,4)[::-1,:,0].copy()


def write_rgb(path, linear):
    color = np.where(linear<=.0031308,12.92*linear,1.055*np.power(np.maximum(linear,0),1/2.4)-.055)
    color = np.rint(np.clip(color,0,1)*255).astype(np.uint8)
    height,width = color.shape[:2]
    def chunk(kind, data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
    header = struct.pack(">2I5B",width,height,8,2,0,0,0)
    rows = b"".join(b"\0"+row.tobytes() for row in np.broadcast_to(color,(height,width,3)))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",zlib.compress(rows,6))+chunk(b"IEND",b""))


def globe_texture(derivatives, receipt, output):
    variant = receipt["sourceDerivatives"]["textures"]["4096"]
    values = {}
    for key in ("image","coverage"):
        path = derivatives/variant[key]
        if digest(path) != variant[key+"Sha256"]:
            raise ValueError(f"4K Mercury {key} does not match the approved derivative")
        image = bpy.data.images.load(str(path),check_existing=False)
        image.colorspace_settings.name = "Non-Color"
        values[key] = pixels(image)
        bpy.data.images.remove(image)
    gray = values["image"]
    gray = np.where(gray<=.04045,gray/12.92,np.power((gray+.055)/1.055,2.4))
    mask = values["coverage"][...,None]
    write_rgb(output,gray[...,None]*mask+np.array([.064,.071,.078],dtype=np.float32)*(1-mask))


def app_vector(vector):
    x,y,z = vector
    return [float(x),float(z),float(-y)]


def pose(scene, frame):
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    camera = scene.camera.evaluated_get(graph).matrix_world
    sun, = [obj for obj in scene.objects if obj.type=="LIGHT"]
    light = sun.evaluated_get(graph).matrix_world
    return {"camera":app_vector(camera.translation/RADIUS),
            "up":app_vector(camera.to_quaternion()@Vector((0,1,0))),
            "sun":app_vector(light.to_quaternion()@Vector((0,0,1)))}


def track(scene):
    return [pose(scene,frame) for frame in range(1,scene.frame_end+2,4)]


def write_view(key, spec, derivatives, receipt, output, scratch):
    photo_scene, clay_scene, bounds = spec
    scene = bpy.data.scenes[photo_scene]
    bpy.context.window.scene = scene
    surface, = [obj for obj in scene.objects if obj.type=="MESH"]
    radial_offset = 0 if key=="globe" else 1
    scene.frame_set(1)
    camera = scene.camera
    target = camera.parent.location/RADIUS if camera.parent else Vector((0,0,0))
    target.z += radial_offset
    display = scratch / f"{key}-display.png"
    if key=="globe":
        globe_texture(derivatives,receipt,display)
    else:
        image = bpy.data.images[f"MESSENGER LOI / {key}"]
        if not image.packed_file:
            raise ValueError("Missing Caloris texture")
        write_rgb(display,pixels(image)[...,None])

    frames = track(scene)
    if clay_scene:
        bpy.context.window.scene = bpy.data.scenes[clay_scene]
        clay = track(bpy.context.window.scene)
    else:
        # Global survey lighting is illustrative. Caloris retains the two reviewed light tracks.
        clay = []
        initial = frames[0]
        x,y,z = initial["sun"]
        for index in range(len(frames)):
            angle = math.tau*index/(len(frames)-1)
            clay.append({**initial,"sun":[x*math.cos(angle)+z*math.sin(angle),y,
                                          z*math.cos(angle)-x*math.sin(angle)]})
    for sample in frames+clay:
        sample["camera"][1] += radial_offset
    if (math.dist(frames[0]["camera"],frames[len(frames)//4]["camera"])<.001
            or math.dist(clay[0]["sun"],clay[len(clay)//4]["sun"])<.001):
        raise ValueError(f"{key} camera or survey motion is static after Blender evaluation")
    bpy.context.window.scene = scene
    scene.frame_set(1)
    material = bpy.data.materials.new("MESSENGER low-incidence display")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = 1
    shader.inputs["Specular IOR Level"].default_value = 0
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = bpy.data.images.load(str(display),check_existing=False)
    texture.image.pack()
    tree.links.new(texture.outputs["Color"],shader.inputs["Base Color"])
    tree.links.new(texture.outputs["Color"],shader.inputs["Emission Color"])
    shader.inputs["Emission Strength"].default_value = .44 if key=="globe" else .27
    surface.material_slots[0].link = "OBJECT"
    surface.material_slots[0].material = material
    surface.scale = (1/RADIUS,)*3
    surface.location.z = radial_offset
    bpy.ops.object.select_all(action="DESELECT")
    surface.select_set(True)
    bpy.context.view_layer.objects.active = surface
    asset = output / f"{key}.glb"
    bpy.ops.export_scene.gltf(filepath=str(asset),export_format="GLB",use_selection=True,use_active_scene=True,
                              export_yup=True,export_cameras=False,export_lights=False,export_animations=False,
                              export_image_format="AUTO",export_extras=False)
    with asset.open("rb") as stream:
        magic,version,size,length,kind = struct.unpack("<5I",stream.read(20))
        content = json.loads(stream.read(length))
    if ((magic,version,kind)!=(0x46546c67,2,0x4e4f534a) or size!=asset.stat().st_size
            or any("uri" in obj for obj in content["buffers"]+content["images"])):
        raise ValueError("Mercury export must embed its texture and buffers")
    primitives = [prim for mesh in content["meshes"] for prim in mesh["primitives"]]
    if len(primitives)!=1 or len(content["images"])!=1:
        raise ValueError(f"Unexpected extra geometry or images exported for {key}")
    triangles = sum(content["accessors"][prim["indices"]]["count"]//3 for prim in primitives)
    width = 4096 if key=="globe" else 2048
    manifest = {
        "schemaVersion":1,"view":key,"boundsWestEastSouthNorth":bounds,
        "body":{"id":"solar:mercury","meanRadiusKm":RADIUS},
        "geometry":{"radiusUnits":1,"metersPerUnit":RADIUS*1000,"reliefScale":1},
        "asset":{"bytes":size,"sha256":digest(asset),"triangles":triangles},
        "textures":{"color":{"width":width,"height":width//2 if key=="globe" else width}},
        "review":{"blendSha256":receipt["blendSha256"],"sourceScene":photo_scene,"surveyScene":clay_scene},
        "motion":{"target":app_vector(target),"orthographicWidth":camera.data.ortho_scale/RADIUS,
                  "periodSeconds":scene.frame_end/scene.render.fps,"scientific":frames,"artistic":clay},
        "processingNote":("Blue-gray marks gaps in the global photographs. Elevations are shown at 1× relief." if key=="globe" else
                          "Calibrated local grayscale imagery and measured terrain at 1× relief. Individual crater-wall alignment remains uncertain."),
        "sources":SOURCES,
    }
    (output/f"{key}.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(f"{key}: {size:,} bytes, {triangles:,} triangles",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("derivatives",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    receipt = json.loads((DOCS/"phase7-mercury-globe-results.json").read_bytes())
    if receipt["status"]!="passed" or digest(Path(bpy.data.filepath))!=receipt["blendSha256"]:
        raise ValueError("Open the approved Mercury globe master")
    output = args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        for key,spec in VIEWS.items():
            write_view(key,spec,args.derivatives.resolve(),receipt,output,Path(temporary))
