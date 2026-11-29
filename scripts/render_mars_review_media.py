"""Audit the saved Mars proof and render browser-ready loops without changing it."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


CLIPS = (
    ("mars-turntable.mp4", "Historical sunlight and turntable", "camera"),
    ("mars-light-sweep.mp4", "Illustrative survey light sweep", "sun"),
)
FRAME_SAMPLES = (1, 61, 121, 181)
PREVIEW_SIZE = 640
RENDER_SAMPLES = 16


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sha_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def require(test, message):
    if not test:
        raise ValueError(message)


def audit_scene(scene, moving, receipt):
    bpy.context.window.scene = scene
    surfaces = [obj for obj in scene.objects if obj.get("catalog_id") == "solar:mars"]
    lights = [obj for obj in scene.objects if obj.type == "LIGHT"]
    require(len(surfaces) == len(lights) == 1 and lights[0].data.type == "SUN",
            f"Unexpected review objects in {scene.name}.")
    surface, sun = surfaces[0], lights[0]
    mesh = surface.data
    require(len(mesh.vertices) == receipt["vertices"] and len(mesh.polygons) == receipt["faces"],
            "The review geometry does not match its receipt.")
    expected_frames = (1, receipt["animationFrames"], receipt["fps"], 1)
    actual_frames = (scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base)
    require(actual_frames == expected_frames, f"Unexpected timing in {scene.name}.")
    identity = Matrix.Identity(4)
    rows = []
    for frame in FRAME_SAMPLES:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        matrix = surface.evaluated_get(graph).matrix_world
        require(all(abs(a - b) < 1e-7 for row, expected in zip(matrix, identity)
                    for a, b in zip(row, expected)), "Mars moved during the inspection.")
        camera = scene.camera.evaluated_get(graph).matrix_world.translation
        sunlight = sun.evaluated_get(graph).matrix_world.to_3x3() @ Vector((0, 0, 1))
        rows.append((camera.copy(), sunlight.normalized()))
    errors = {}
    for name, initial, index in (("camera", rows[0][0], 0), ("sun", rows[0][1], 1)):
        errors[name] = max(
            (row[index] - (Matrix.Rotation(math.radians(90 * i), 3, "Z") @ initial
                           if name == moving else initial)).length
            for i, row in enumerate(rows)
        )
    require(max(errors.values()) < 1e-5, f"Unexpected motion in {scene.name}: {errors}.")
    samples = [{"frame": frame, "cameraPosition": list(row[0]), "directionToSun": list(row[1])}
               for frame, row in zip(FRAME_SAMPLES, rows)]
    return {"scene": scene.name, "moving": moving, "maximumTransformErrors": errors, "frames": samples}


def checked_command(args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def render_clip(scene, staging, output, ffmpeg, ffprobe):
    bpy.context.window.scene = scene
    settings = scene.render
    settings.resolution_x = settings.resolution_y = PREVIEW_SIZE
    settings.resolution_percentage = 100
    scene.eevee.taa_render_samples = RENDER_SAMPLES
    settings.image_settings.file_format = "FFMPEG"
    settings.ffmpeg.format = "MPEG4"
    settings.ffmpeg.codec = "H264"
    settings.ffmpeg.audio_codec = "NONE"
    settings.ffmpeg.constant_rate_factor = "HIGH"
    settings.filepath = str(staging / "clip-")
    bpy.ops.render.render(animation=True)
    video, = staging.glob("*.mp4")
    intermediate = staging / "browser.mp4"
    checked_command([ffmpeg, "-v", "error", "-nostdin", "-i", str(video), "-c", "copy",
                     "-movflags", "+faststart", str(intermediate)])
    metadata = json.loads(checked_command([ffprobe, "-v", "error", "-show_streams", "-show_format",
                                           "-of", "json", str(intermediate)]))
    stream, = metadata["streams"]
    shape = (stream["width"], stream["height"])
    count, fps = int(stream["nb_frames"]), int(stream["r_frame_rate"].split("/")[0])
    duration = float(metadata["format"]["duration"])
    require(shape == (PREVIEW_SIZE, PREVIEW_SIZE) and stream["codec_name"] == "h264"
            and stream["pix_fmt"] == "yuv420p" and stream["r_frame_rate"] == f"{fps}/1"
            and count == 240 and fps == 30 and abs(duration - 8) < .001,
            f"Unexpected browser media attributes for {output.name}.")
    checked_command([ffmpeg, "-v", "error", "-xerror", "-nostdin", "-i", str(intermediate),
                     "-f", "null", "-"])
    intermediate.replace(output)
    return {"file": output.name, "sha256": digest(output), "bytes": output.stat().st_size,
            "width": shape[0], "height": shape[1], "frames": count, "fps": fps, "durationSeconds": duration,
            "codec": stream["codec_name"], "pixelFormat": stream["pix_fmt"], "fullDecodePassed": True}


def run(receipt_path, derivative_manifest, output, ffmpeg, ffprobe):
    blend = Path(bpy.data.filepath)
    receipt = json.loads(receipt_path.read_bytes())
    original_sha = digest(blend)
    require(receipt["sha256"] == original_sha and receipt["file"] == blend.name,
            "Saved Blender file does not match the build receipt.")
    require(receipt["inputManifestSha256"] == digest(derivative_manifest),
            "Derivative manifest does not match the Blender receipt.")
    inputs = json.loads(derivative_manifest.read_bytes())
    packed = [image for image in bpy.data.images if image.packed_file]
    require(len(packed) == 1 and sha_bytes(packed[0].packed_file.data) == inputs["files"]["viking-8192.png"]["sha256"],
            "The saved project is missing its verified packed Viking texture.")
    require(set(receipt["scenes"]) == {scene.name for scene in bpy.data.scenes}, "Unexpected review scenes.")

    output.mkdir(parents=True, exist_ok=True)
    videos = []
    for scene_name, (filename, title, moving) in zip(receipt["scenes"], CLIPS):
        scene = bpy.data.scenes[scene_name]
        audit = audit_scene(scene, moving, receipt)
        with TemporaryDirectory(dir=output, prefix=".render-") as directory:
            result = render_clip(scene, Path(directory), output / filename, ffmpeg, ffprobe)
        videos.append({**result, "label": title, "sceneAudit": audit})
    require(digest(blend) == original_sha, "The saved Blender project changed during the review render.")
    result = {"status": "passed", "blenderVersion": bpy.app.version_string, "blendSha256": original_sha,
              "packedVikingSha256": inputs["files"]["viking-8192.png"]["sha256"],
              "historicalEpochTdbJd": receipt["historicalEpochTdbJd"], "samplesPerFrame": RENDER_SAMPLES,
              "clips": videos}
    (output / "mars-motion-review.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("MARS_REVIEW " + json.dumps({"status": result["status"], "clips": [row["file"] for row in videos]}),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("receipt_path", "derivative_manifest", "output", "ffmpeg", "ffprobe"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    run(**vars(parser.parse_args(sys.argv[sys.argv.index("--") + 1:])))
