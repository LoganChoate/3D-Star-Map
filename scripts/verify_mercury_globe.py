"""Verify a packed Mercury master offline and capture a still and orbit excerpt."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_caloris_review import RADIUS


def require(condition, message):
    if not condition:
        raise ValueError(message)


def capture(scene, output):
    ffmpeg,ffprobe = shutil.which("ffmpeg"),shutil.which("ffprobe")
    require(ffmpeg and ffprobe, "FFmpeg and FFprobe are required")
    still = output/"mercury-globe.png"
    clip = output/"mercury-orbit.mp4"
    scene.eevee.taa_render_samples = 4
    scene.render.resolution_x,scene.render.resolution_y = 960,720
    scene.render.image_settings.file_format = "PNG"
    scene.frame_set(1)
    scene.render.filepath = str(still)
    bpy.ops.render.render(write_still=True)
    scene.render.resolution_x,scene.render.resolution_y = 720,540
    start = perf_counter()
    with TemporaryDirectory(dir=output) as temporary:
        for i, frame in enumerate(range(1,241,3)):
            scene.frame_set(frame)
            scene.render.filepath = str(Path(temporary)/f"frame-{i:03d}.png")
            bpy.ops.render.render(write_still=True)
        subprocess.run([ffmpeg,"-v","error","-y","-framerate","10","-i",str(Path(temporary)/"frame-%03d.png"),
                        "-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-movflags","+faststart",str(clip)],check=True)
    elapsed = perf_counter()-start
    probe = subprocess.check_output([ffprobe,"-v","error","-select_streams","v:0","-count_frames",
                                    "-show_entries","stream=nb_read_frames,width,height","-of","json",str(clip)])
    stream = json.loads(probe)["streams"][0]
    require(stream == {"width":720,"height":540,"nb_read_frames":"80"}, "Unexpected orbit video decode")
    hashes = subprocess.check_output([ffmpeg,"-v","error","-i",str(clip),"-f","framemd5","-"],text=True)
    frame_digests = {line.rsplit(",",1)[1].strip() for line in hashes.splitlines() if line and not line.startswith("#")}
    require(len(frame_digests)>=70, "Orbit frames are unexpectedly static")
    return {"still":still.name,"clip":clip.name,"seconds":8,"fps":10,"decodedFrames":80,
            "uniqueDecodedFrames":len(frame_digests),"headlessCaptureSeconds":round(elapsed,2),
            "sha256":{p.name:sha256(p.read_bytes()).hexdigest() for p in (still,clip)}}


def report_globe(directory, output, skip_render):
    require(not bpy.app.online_access,"Open Blender with --offline-mode")
    source = json.loads((directory/"derivatives.json").read_bytes())
    scene = bpy.context.window.scene
    require(scene.name=="00 Mercury Globe","Incorrect opening scene")
    for name in ("01 Caloris Rim and Ailey","02 Eastern Basin Interior","03 Rim - terrain light",
                 "04 Interior - terrain light","05 Caloris locator"):
        require(name in bpy.data.scenes,"Missing Caloris scene "+name)
    master = Path(bpy.data.filepath)
    file_hash = sha256(master.read_bytes()).hexdigest()
    material = scene.objects["Mercury · 1× measured relief"].data.materials[0]
    packed = {n.image.name:n.image for n in material.node_tree.nodes if n.type=="TEX_IMAGE"}
    require(len(packed)==2,"Wrong globe material resources")
    for kind in ("image","coverage"):
        variant = source["textures"]["8192"]
        image = packed[variant[kind]]
        require(tuple(image.size)==(8192,4096) and image.packed_file
                and sha256(image.packed_file.data).hexdigest()==variant[kind+"Sha256"],"Packed PNG hash differs")
    require(all(im.packed_file for im in bpy.data.images if im.source=="FILE" and im.users),
            "Unpacked external image dependency")

    mesh = scene.objects["Mercury · 1× measured relief"].data
    rows,cols = 512,1024
    require(len(mesh.vertices)==(rows-1)*cols+2,"Mesh size mismatch")
    xyz = np.empty((len(mesh.vertices),3), dtype=np.float32)
    mesh.vertices.foreach_get("co",xyz.ravel())
    centers = np.load(directory/source["terrain"]["meters"], allow_pickle=False)
    sampled = 0
    worst = 0.
    for j in [1,32,144,226,256,372,511]:
        for i in [0,1,45,510,512,880,1023]:
            point = xyz[(j-1)*cols+i].astype(float)
            radii = centers[np.ix_([2*j-1,2*j],[(2*i-1)%(2*cols),2*i])]
            h = float(np.nanmean(radii)) if np.isfinite(radii).any() else 0
            error = abs((np.linalg.norm(point)-RADIUS)*1000-h)
            worst = max(worst,error)
            target = np.array([math.sin(math.pi*j/rows)*math.cos(2*math.pi*i/cols-math.pi),
                               math.sin(math.pi*j/rows)*math.sin(2*math.pi*i/cols-math.pi),
                               math.cos(math.pi*j/rows)])
            require(error<.3 and np.allclose(point/np.linalg.norm(point),target,atol=1e-7),"Globe geometry differs")
            sampled += 1
    for vertex, rim, sign in ((xyz[-2],centers[0],1),(xyz[-1],centers[-1],-1)):
        height = float(np.nanmean(rim)) if np.isfinite(rim).any() else 0
        require(not vertex[:2].any() and abs((sign*float(vertex[2])-RADIUS)*1000-height)<.3,
                "Polar height differs")

    corners = np.empty(len(mesh.loops),dtype=np.int32)
    mesh.loops.foreach_get("vertex_index",corners)
    uv = np.empty((len(corners),2),dtype=np.float32)
    mesh.uv_layers.active.data.foreach_get("uv",uv.ravel())
    for poly in (0,cols-1,(rows-2)*cols-1,len(mesh.polygons)-1):
        face = mesh.polygons[poly]
        idx = slice(face.loop_start,face.loop_start+face.loop_total)
        us = uv[idx,0]
        require(float(np.ptp(us))<=1/cols+1e-6,"UV unexpectedly crosses antimeridian")
        require(face.normal.dot(Vector(xyz[corners[idx]].mean(axis=0)))>0,"Inverted surface face")
    require(np.count_nonzero(uv[:,1]==1)==cols and np.count_nonzero(uv[:,1]==0)==cols,
            "UV poles do not stay at opposite texture boundaries")
    scene.frame_set(1)
    projected_diameter = 2*np.linalg.norm(xyz.astype(float),axis=1).max()/scene.camera.data.ortho_scale
    aspect = scene.render.resolution_x/scene.render.resolution_y
    require(projected_diameter * aspect < .91, "Globe limb falls too close to the camera border")
    cal_projected = []
    for name in ("rim","interior"):
        point = scene.objects["Caloris "+name+" window"].data.splines[0].points[0].co.to_3d()
        xy = world_to_camera_view(scene,scene.camera,point)
        require(0<xy.x<1 and 0<xy.y<1 and xy.z>0
                and point.dot(scene.camera.matrix_world.translation)>0,"Caloris window behind opening globe")
        cal_projected.append([xy.x,xy.y])
    original = scene.camera.matrix_world.translation.copy()
    scene.frame_set(361)
    opposite = scene.camera.matrix_world.translation.copy()
    require(original.xy.normalized().dot(opposite.xy.normalized())<-.999,"Orbit direction/period differs")
    output.mkdir(parents=True,exist_ok=True)
    report = {"status":"passed","offlineReopen":True,"blender":bpy.app.version_string,"openingScene":scene.name,
              "blend":master.name,"blendSha256":file_hash,"blendBytes":master.stat().st_size,
              "vertices":len(xyz),"meshControlSamples":sampled+2,"maxRadiusConversionErrorMeters":worst,
              "sceneNames":list(bpy.data.scenes.keys()),"calorisLocatorStartScreen":cal_projected,
              "orbitSeconds":24,"poleAndLongitudeSeam":"passed","sourceDerivatives":source}
    if not skip_render:
        report["media"] = capture(scene,output)
    require(file_hash==sha256(master.read_bytes()).hexdigest(),"Master changed during verification")
    (output/"mercury-globe-results.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("MERCURY_GLOBE_PASSED",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("derivatives",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--skip-render",action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    report_globe(args.derivatives.resolve(),args.output.resolve(),args.skip_render)
