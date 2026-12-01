"""Add the measured globe to a copy of the approved Caloris review file."""
import argparse
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_caloris_review import RADIUS, REGIONS, actor, camera, configure


def geometry(heights, reference_radius=RADIUS, name="Mercury V02 global measured relief"):
    """Average both sides of each vertex on the map grid, including the antimeridian."""
    height, width = (size // 2 for size in heights.shape)
    azimuth = np.linspace(-math.pi,math.pi,width,endpoint=False)
    latitude = math.pi/2 - np.arange(1,height)*math.pi/height
    # Every nonpolar vertex sits between four source cells in the 2048 × 1024 grid.
    # Pair column 2i-1 with column 2i at longitude -180° + i*360°/width.
    pairs = heights[1:-1].reshape(height-1,2,width,2)
    samples = np.concatenate((np.roll(pairs[:,:,:,1],1,axis=2),pairs[:,:,:,0]),axis=1)
    count = np.isfinite(samples).sum(axis=1)
    meters = np.divide(np.nansum(samples,axis=1),count,where=count>0,out=np.zeros(count.shape))
    polar_m = []
    for row in (heights[0],heights[-1]):
        available = row[np.isfinite(row)]
        polar_m.append(float(available.mean()) if available.size else 0.)
    radius = reference_radius + meters/1000
    coslat, sinlat = np.cos(latitude)[:,None], np.sin(latitude)[:,None]
    positions = np.stack((radius*coslat*np.cos(azimuth),radius*coslat*np.sin(azimuth),
                          radius*sinlat),axis=-1)
    points = np.vstack((positions.reshape(-1,3), [0,0,reference_radius+polar_m[0]/1000],
                        [0,0,-reference_radius-polar_m[1]/1000])).astype(np.float32)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co",points.ravel())

    columns = np.arange(width,dtype=np.int32)
    next_column = (columns+1)%width
    rings = np.arange((height-1)*width,dtype=np.int32).reshape(height-1,width)
    quads = np.stack((rings[:-1],rings[1:],rings[1:,next_column],rings[:-1,next_column]),axis=-1)
    top = np.column_stack((np.full(width,len(points)-2,dtype=np.int32),rings[0],rings[0,next_column]))
    bottom = np.column_stack((rings[-1],np.full(width,len(points)-1,dtype=np.int32),rings[-1,next_column]))
    corners = np.concatenate((quads.ravel(),top.ravel(),bottom.ravel()))
    offsets = np.concatenate((np.arange(quads.size//4,dtype=np.int32)*4,
                              quads.size+np.arange(2*width,dtype=np.int32)*3))
    mesh.loops.add(corners.size)
    mesh.loops.foreach_set("vertex_index",corners)
    mesh.polygons.add(len(offsets))
    mesh.polygons.foreach_set("loop_start",offsets)
    mesh.polygons.foreach_set("use_smooth",np.ones(len(offsets),dtype=bool))
    mesh.update(calc_edges=True)

    u = (corners%width)/width
    v = 1 - (corners//width+1)/height
    u_quad = u[:quads.size].reshape(height-2,width,4)
    u_quad[:,-1,2:] = 1
    u_top = u[quads.size:quads.size+top.size].reshape(width,3)
    u_top[:,0] = (columns+.5)/width
    u_top[-1,2] = 1
    v[quads.size:quads.size+top.size:3] = 1
    u_bottom = u[quads.size+top.size:].reshape(width,3)
    u_bottom[:,1] = (columns+.5)/width
    u_bottom[-1,2] = 1
    v[quads.size+top.size+1::3] = 0
    mesh.uv_layers.new(name="Longitude and latitude").data.foreach_set(
        "uv",np.column_stack((u,v)).astype(np.float32).ravel())
    return mesh, {"unsupportedVertices":int(np.count_nonzero(count==0)),
                  "polarHeightsMeters":polar_m,"vertices":len(points),"faces":len(offsets)}


def packed_texture(tree,path, noncolor=False):
    image = bpy.data.images.load(str(path))
    image.pack()
    if noncolor:
        image.colorspace_settings.name = "Non-Color"
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    # Repeat at the longitude seam, use the pole edge for both ends of V.
    uv = tree.nodes.new("ShaderNodeTexCoord")
    separate = tree.nodes.new("ShaderNodeSeparateXYZ")
    clamp = tree.nodes.new("ShaderNodeClamp")
    clamp.inputs["Min"].default_value = .5/image.size[1]
    clamp.inputs["Max"].default_value = 1-.5/image.size[1]
    combine = tree.nodes.new("ShaderNodeCombineXYZ")
    tree.links.new(uv.outputs["UV"],separate.inputs[0])
    tree.links.new(separate.outputs["X"],combine.inputs["X"])
    tree.links.new(separate.outputs["Y"],clamp.inputs["Value"])
    tree.links.new(clamp.outputs[0],combine.inputs["Y"])
    tree.links.new(combine.outputs[0],tex.inputs["Vector"])
    return tex


def surface_material(directory,variant):
    material = bpy.data.materials.new("USGS global LOI with measured coverage")
    material.use_nodes = True
    tree = material.node_tree
    color = packed_texture(tree,directory/variant["image"])
    coverage = packed_texture(tree,directory/variant["coverage"],True)
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.inputs[1].default_value = (.064,.071,.078,1)
    tree.links.new(coverage.outputs["Color"],mix.inputs[0])
    tree.links.new(color.outputs["Color"],mix.inputs[2])
    bsdf = tree.nodes.get("Principled BSDF")
    bsdf.inputs["Specular IOR Level"].default_value = 0
    bsdf.inputs["Roughness"].default_value = 1
    bsdf.inputs["Emission Strength"].default_value = .44
    for name in ("Base Color","Emission Color"):
        tree.links.new(mix.outputs[0],bsdf.inputs[name])
    return material


def radial(lon,lat,radius=RADIUS):
    lon,lat = math.radians(lon),math.radians(lat)
    return Vector((radius*math.cos(lat)*math.cos(lon),radius*math.cos(lat)*math.sin(lon),radius*math.sin(lat)))


def window_markers(scene):
    mat = bpy.data.materials.new("Caloris locator outlines")
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Emission Color"].default_value = (.11,.82,.63,1)
    shader.inputs["Emission Strength"].default_value = .8
    group = bpy.data.collections.new("Caloris review windows")
    scene.collection.children.link(group)
    for name,(west,east,south,north) in REGIONS.items():
        curve = bpy.data.curves.new(name, "CURVE")
        curve.dimensions = "3D"
        curve.bevel_depth = 3.8
        segments = np.linspace(0,1,24,endpoint=False)
        outline = [(west+t*(east-west),north) for t in segments]
        outline += [(east,north-t*(north-south)) for t in segments]
        outline += [(east-t*(east-west),south) for t in segments]
        outline += [(west,south+t*(north-south)) for t in segments]
        line = curve.splines.new("POLY")
        line.points.add(len(outline)-1)
        line.use_cyclic_u = True
        for point,(lon,lat) in zip(line.points,outline):
            point.co = (*radial(lon,lat,RADIUS+7),1)
        obj = bpy.data.objects.new("Caloris "+name+" window",curve)
        group.objects.link(obj)
        curve.materials.append(mat)


def build(directory, output):
    report = json.loads((directory/"derivatives.json").read_bytes())
    require_files = list(report["textures"].values())+[report["terrain"]]
    from hashlib import file_digest
    for group in require_files:
        for name in ("image","coverage","meters"):
            if name in group:
                with (directory/group[name]).open("rb") as stream:
                    if file_digest(stream,"sha256").hexdigest() != group[name+"Sha256"]:
                        raise ValueError("Derivative changed: "+group[name])
    heights = np.load(directory/report["terrain"]["meters"],allow_pickle=False)
    scene = bpy.data.scenes.new("00 Mercury Globe")
    configure(scene,"global","globe")
    scene.frame_end = 720
    scene.render.resolution_x,scene.render.resolution_y = 1200,900
    mesh, stats = geometry(heights)
    globe = actor(scene,"Mercury · 1× measured relief",mesh)
    globe["radius_km"] = RADIUS
    globe["terrain_unsupported_vertices"] = stats["unsupportedVertices"]
    globe["polar_heights_m"] = stats["polarHeightsMeters"]
    globe.data.materials.append(surface_material(directory,report["textures"]["8192"]))
    for title in ("01 Caloris Rim and Ailey","02 Eastern Basin Interior"):
        if bpy.data.scenes.get(title) is None:
            raise ValueError("Open the approved Caloris master first: "+title)
    rig = actor(scene,"Mercury orbit · 24 s",None)
    cam = camera(scene,(0,0,0),radial(170,24,9800),7400,rig)
    cam.data.clip_start,cam.data.clip_end = 10,20000
    for frame, rad in ((1,0),(721,math.tau)):
        rig.rotation_euler.z = rad
        rig.keyframe_insert(data_path="rotation_euler",frame=frame,index=2)
    for key in rig.animation_data.action.fcurves[0].keyframe_points:
        key.interpolation = "LINEAR"
    lamp = actor(scene,"Illustrative sunlight",bpy.data.lights.new("Mercury Sun","SUN"))
    lamp.data.energy = 2.05
    lamp.data.angle = math.radians(9)
    lamp.rotation_euler = (-radial(143,30,1)).to_track_quat("-Z","Y").to_euler()
    window_markers(scene)
    scene.frame_set(1)
    bpy.context.window.scene = scene
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.clip_end = 30000
                space.overlay.show_overlays = False
                space.shading.type = "MATERIAL"
                space.shading.use_scene_lights = space.shading.use_scene_world = True
                space.region_3d.view_perspective = "CAMERA"
    text = bpy.data.texts.new("Read me - Mercury globe")
    text.write("Global overview with true-scale relief and illustrative lighting. The outlined areas lead to the proven Caloris scenes in the scene selector. Gray-blue areas mark missing data in the single-band LOI source. "+
               "The 8K global display texture is packed. A separate 4K texture and coverage map are saved with the globe derivatives. "+
               "The V02 terrain uses the 2439.4 km Mercury datum. Reference-sphere heights fill unsupported vertices. "+
               "Imagery: Applied Coherent Technology / NASA MESSENGER / JHUAPL / ASU / Carnegie. Elevation: K. J. Becker et al., USGS.")
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)/output.name
        bpy.ops.wm.save_as_mainfile(filepath=str(stage),compress=True)
        stage.replace(output)
    print(json.dumps(stats),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("derivatives",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    build(args.derivatives.resolve(),args.output.resolve())
