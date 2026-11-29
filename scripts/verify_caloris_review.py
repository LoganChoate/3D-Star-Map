"""Reopen the packed Caloris preview in offline Blender, audit geometry and capture its real camera."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cmd(*args, raw_input=None):
    return subprocess.run(args, input=raw_input, stdout=subprocess.PIPE, check=True).stdout


def load_checked(path, expected):
    require(sha(path) == expected, f"Source file hash differs: {path.name}")
    return np.load(path, allow_pickle=False)


def inspect_geometry(obj, heights, bounds):
    mesh = obj.data
    require(np.allclose(obj.matrix_world, np.eye(4)), "Terrain was moved or scaled")
    require(len(mesh.vertices) == heights.size and len(mesh.polygons) > 0, "Wrong grid size")
    vertices = np.empty(heights.size * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", vertices)
    west, south, east, north = bounds
    lon, lat = np.radians([(west+east)/2, (south+north)/2])
    east_vector = [-np.sin(lon), np.cos(lon), 0]
    north_vector = [-np.sin(lat)*np.cos(lon), -np.sin(lat)*np.sin(lon), np.cos(lat)]
    up_vector = [np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)]
    xyz = vertices.reshape(-1, 3).astype(np.float64) @ np.array([east_vector, north_vector, up_vector])
    xyz += 2439.4 * np.array(up_vector)
    radius = np.linalg.norm(xyz, axis=1)
    actual_height = (radius.reshape(heights.shape)-2439.4)*1000
    lon_samples = np.degrees(np.arctan2(xyz[:,1],xyz[:,0])).reshape(heights.shape) % 360
    lat_samples = np.degrees(np.arcsin(xyz[:,2]/radius)).reshape(heights.shape)
    expected_lon = west+(np.arange(heights.shape[1])+.5)/64
    expected_lat = north-(np.arange(heights.shape[0])+.5)/64
    height_error = float(np.max(abs(actual_height-heights)))
    angle_error = float(max(np.max(abs(lon_samples-expected_lon)), np.max(abs(lat_samples-expected_lat[:,None]))))
    require(height_error < .04 and angle_error < .000002, "Elevation or placement differs from source")
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    uv = np.empty(len(indices)*2,dtype=np.float32)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    rows, cols = np.divmod(indices,512)
    uv_error = float(max(np.max(abs(uv[::2]-(cols+.5)/512)),np.max(abs(uv[1::2]-(1-(rows+.5)/512)))))
    require(uv_error < .000001, "Texture is shifted or flipped relative to the terrain")
    return {"vertices":len(mesh.vertices),"faces":len(mesh.polygons),"maxHeightErrorMeters":height_error,
            "maxCoordinateErrorDegrees":angle_error,"maxUvError":uv_error}, vertices.reshape(-1,3)


def inspect_image(obj, source, lo, hi, ffmpeg):
    images = {node.image for slot in obj.material_slots if slot.material and slot.material.use_nodes
              for node in slot.material.node_tree.nodes if node.type=="TEX_IMAGE" and node.image}
    require(len(images)==1, "Expected one region image on the textured material")
    image, = images
    require(image.packed_file and tuple(image.size)==(2048,2048), "Missing packed 2K texture")
    packed = bytes(image.packed_file.data)
    decoded = cmd(ffmpeg,"-v","error","-i","pipe:0","-f","rawvideo","-pix_fmt","gray16le","pipe:1",raw_input=packed)
    actual = np.frombuffer(decoded,dtype="<u2").reshape(source.shape)
    expected = np.rint(65535*np.clip((source-lo)/(hi-lo),0,1)).astype(np.uint16)
    error = int(np.max(np.abs(actual.astype(np.int32)-expected)))
    require(error<=1, f"Packed texture differs from measured reflectance: {error}")
    return {"packedPngSha256":hashlib.sha256(packed).hexdigest(),"samplesCompared":int(actual.size),
            "max16BitLevelDifference":error,"blenderColorspace":image.colorspace_settings.name}


def motion(scene, textured, ailey_vertex=None):
    previous_camera, previous_lighting = [], []
    projection = None
    for frame in (1,61,121,181):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        cam = scene.camera.evaluated_get(graph)
        previous_camera.append(np.array(cam.matrix_world))
        lights = [o.evaluated_get(graph) for o in scene.objects if o.type=="LIGHT"]
        previous_lighting.append(np.concatenate([np.array(o.matrix_world).ravel() for o in lights]))
        if frame==1 and ailey_vertex is not None:
            point = world_to_camera_view(scene,cam,Vector(ailey_vertex))
            require(0<point.x<1 and 0<point.y<1 and point.z>0, "Ailey outside the opening camera")
            projection = [point.x,point.y,point.z]
    camera_change = max(float(np.max(abs(m-previous_camera[0]))) for m in previous_camera)
    light_change = max(float(np.max(abs(m-previous_lighting[0]))) for m in previous_lighting)
    require(camera_change>.01 if textured else light_change>.01, f"Expected motion missing in {scene.name}")
    if not textured:
        require(camera_change<.001,"Terrain lighting inspection camera moved")
    scene.frame_set(1)
    return {"scene":scene.name,"type":"textured orbit" if textured else "terrain light sweep",
            "cameraMatrixChange":camera_change,"lightMatrixChange":light_change,"aileyFrame1CameraXYZ":projection}


def capture(scene, out, ffmpeg, ffprobe):
    bpy.context.window.scene = scene
    scene.frame_set(1)
    scene.render.resolution_percentage=100
    scene.render.resolution_y=round(scene.render.resolution_y/scene.render.resolution_x * 720 / 2)*2
    scene.render.resolution_x=720
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode="RGB"
    scene.render.image_settings.color_depth="8"
    scene.render.use_file_extension=True
    scene.render.film_transparent=False
    # The regular camera, materials, illumination and color pipeline stay active.
    scene.eevee.taa_render_samples=4
    scene.frame_start, scene.frame_end, scene.frame_step=1,119,2
    with tempfile.TemporaryDirectory(dir=out,prefix=".camera-") as folder:
        tmp=Path(folder)
        scene.render.filepath=str(tmp/"source-")
        bpy.ops.render.render(animation=True,scene=scene.name)
        frames=sorted(tmp.glob("source-*.png"))
        require(len(frames)==60,"Camera capture incomplete")
        for idx,frame in enumerate(frames):
            frame.rename(tmp/f"review-{idx:03d}.png")
        still=out/"caloris-rim.png"
        shutil.copyfile(tmp/"review-000.png",still)
        clip=out/"caloris-orbit.mp4"
        cmd(ffmpeg,"-y","-v","error","-framerate","15","-i",str(tmp/"review-%03d.png"),
            "-c:v","libx264","-crf","17","-pix_fmt","yuv420p","-movflags","+faststart",str(tmp/"review.mp4"))
        data=json.loads(cmd(ffprobe,"-v","error","-show_streams","-of","json",str(tmp/"review.mp4")))["streams"][0]
        require(int(data["nb_frames"])==60 and data["codec_name"]=="h264" and data["pix_fmt"]=="yuv420p"
                and abs(float(data["duration"])-4)<.01,"Unexpected browser video")
        gray=cmd(ffmpeg,"-v","error","-xerror","-i",str(tmp/"review.mp4"),"-vf","scale=100:64",
                 "-pix_fmt","gray","-f","rawvideo","pipe:1")
        frames=np.frombuffer(gray,dtype=np.uint8).reshape(-1,64,100)
        mean_change=float(np.mean(np.abs(np.diff(frames.astype(float),axis=0))))
        require(len(frames)==60 and np.ptp(frames[0])>30 and mean_change>.1,"Blank or stationary clip")
        (tmp/"review.mp4").replace(clip)
    return {"clip":clip.name,"clipSha256":sha(clip),"still":still.name,"stillSha256":sha(still),
            "renderEngine":scene.render.engine,"samplesPerFrame":4,"width":data["width"],"height":data["height"],
            "fps":15,"durationSeconds":4,"decodedFrames":60,"sourceFrames":[1,119,2],"meanAdjacentLumaChange":mean_change}


def main():
    root=Path(__file__).resolve().parents[2]
    docs=root/"galaxy-map-baseline/docs"
    cache=root/"assets-source/mercury/caloris"
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay-directory",type=Path,help="Keep replay media and the audit separate from the published review.")
    args=parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    out=args.replay_directory.resolve() if args.replay_directory else root/"evidence/phase7/caloris-review"
    report_directory=out if args.replay_directory else docs
    out.mkdir(parents=True,exist_ok=True)
    blend=Path(bpy.data.filepath)
    original=sha(blend)
    require(not bpy.app.online_access,"Blender must be opened with --offline-mode")
    require(bpy.app.version[:2]==(4,4),"Expected Blender 4.4")
    ffmpeg=shutil.which("ffmpeg")
    ffprobe=shutil.which("ffprobe")
    require(ffmpeg and ffprobe,"ffmpeg and ffprobe are required")
    imagery=json.loads((docs/"phase7-caloris-imagery.json").read_bytes())["windows"]
    elevation=json.loads((docs/"phase7-caloris-elevation.json").read_bytes())["windows"]
    regions={}
    for name in ("rim","interior"):
        im=imagery[name]["LOI"]; el=elevation["east-"+name]
        regions[name]=(load_checked(cache/"imagery"/im["array"],im["npySha256"]),
                       load_checked(cache/"dem"/el["metersFilename"],el["metersNpySha256"]),
                       el["requestedEdgesWestSouthEastNorth"])
    lo,hi=np.percentile(np.concatenate([r[0].ravel() for r in regions.values()]),[.5,99.5])
    startup=bpy.context.window.scene
    require(startup.name.startswith("01") and startup.get("display")=="reflectance", "Wrong opening scene")
    audit={}
    views=[]
    for scene in bpy.data.scenes:
        bpy.context.window.scene=scene
        if scene.get("display")=="locator":
            require(scene.camera and any(o.type=="MESH" for o in scene.objects), "Missing basin locator")
            continue
        key=scene["region"]
        source,heights,bounds=regions[key]
        surface,=[o for o in scene.objects if o.type=="MESH" and len(o.data.vertices)==512**2]
        textured=scene["display"]=="reflectance"
        ailey=None
        if textured:
            geo,verts=inspect_geometry(surface,heights,bounds)
            audit[key]={"geometry":geo,"image":inspect_image(surface,source,lo,hi,ffmpeg)}
            if key=="rim":
                landmark=json.loads((docs/"phase7-caloris-alignment.json").read_bytes())["namedCraterContext"]
                east,north=landmark["centerEastNorthDeg"]
                row=int((bounds[3]-north)*64); col=int((east-bounds[0])*64)
                audit[key]["ailey"]={"east":east,"north":north,"nearestRowCol":[row,col],
                                     "elevationMeters":float(heights[row,col])}
                ailey=verts[row*512+col]
        views.append(motion(scene,textured,ailey))
    require(len(bpy.data.scenes)==5 and len(views)==4 and len(audit)==2,"Missing regional views")
    require(all(image.packed_file for image in bpy.data.images if image.source=="FILE" and image.users),
            "External image dependency")
    report={"blender":bpy.app.version_string,"blend":blend.name,"blendSha256":original,"offlineReopen":True,
            "openingScene":startup.name,"regions":audit,"views":views,"scenes":list(bpy.data.scenes.keys())}
    (out/"geometry-reopen.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("CALORIS_GEOMETRY_PASSED",flush=True)
    report["media"]=capture(startup,out,ffmpeg,ffprobe)
    require(original==sha(blend),"Master changed during review")
    report["status"]="passed"
    (report_directory/"phase7-caloris-blender-results.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    print("CALORIS_MEDIA_PASSED",flush=True)


if __name__=="__main__":
    main()
