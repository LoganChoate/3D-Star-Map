"""Reopen a saved Martian moon proof, check it against SBMT, and render local review media."""

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bpy
from mathutils import Matrix, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_mars_review_media import PREVIEW_SIZE, RENDER_SAMPLES, digest, render_clip, require


def mesh_values(collection, field, count, dtype):
    values = np.empty(count, dtype=dtype)
    collection.foreach_get(field, values)
    return values


def verify_surface(obj, source, cache):
    mesh = obj.data
    geometry, coloring = source["geometry"], source["coloring"]
    count = len(mesh.polygons)
    require(count == geometry["triangles"] and len(mesh.vertices) == geometry["vertices"]
            and len(mesh.loops) == count * 3, "Saved mesh counts differ from the source.")
    vertices = mesh_values(mesh.vertices, "co", len(mesh.vertices) * 3, np.float32).reshape(-1, 3)
    indices = mesh_values(mesh.loops, "vertex_index", count * 3, np.int32).reshape(-1, 3)
    a, b, c = vertices.astype(np.float64)[indices].transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    volume = float(np.einsum("ij,ij->", a, cross) / 6)
    require(np.allclose(np.ptp(vertices, axis=0), geometry["axisExtentsKm"], atol=2e-5, rtol=0)
            and abs(volume - geometry["meshVolumeKm3"]) < .01, "Saved size or winding differs.")
    albedo = mesh.attributes["SBMT relative albedo"]
    mask = mesh.attributes["Reflectance reported"]
    require((albedo.domain, albedo.data_type, mask.domain, mask.data_type)
            == ("FACE", "FLOAT", "FACE", "BOOLEAN"), "Expected face-aligned albedo and coverage.")
    reflectance = mesh_values(albedo.data, "value", count, np.float32)
    reported = mesh_values(mask.data, "value", count, np.bool_)
    capture, = [r for r in source["receipts"] if r["name"].endswith("-coloring")]
    archive = cache / "blobs" / capture["sha256"]
    require(digest(archive) == capture["sha256"], "Local coloring archive hash mismatch.")
    with ZipFile(archive) as zipped, zipped.open(coloring["filename"]) as csv:
        wanted = [coloring["columns"].index(k) for k in ("X", "Y", "Z", "Albedo")]
        table = np.loadtxt(csv, delimiter=",", skiprows=2, usecols=wanted)
    require(table.shape == (count, 4), "Unexpected archive coloring size.")
    centroid_error = float(np.max(np.linalg.norm((a + b + c) / 3 - table[:, :3], axis=1)))
    source_values = table[:, 3]
    source_mask = np.isfinite(source_values) & (source_values >= 0)
    require(centroid_error <= 2e-6 and np.array_equal(reported, source_mask)
            and np.array_equal(reflectance[reported], source_values[reported].astype(np.float32)),
            "Saved centroids, coverage, or reflectance have diverged from their matching source facets.")
    require(not np.any(reflectance[~reported]), "Missing values have been populated as measurements.")
    areas = np.linalg.norm(cross, axis=1)
    coverage = float(areas[reported].sum() / areas.sum())
    require(abs(coverage - coloring["finiteAlbedoSurfaceFraction"]) < 1e-6,
            "Area coverage differs from the source.")
    material_indices = mesh_values(mesh.polygons, "material_index", count, np.int32)
    measured_material, = np.unique(material_indices[reported]).tolist()
    missing_slots = np.unique(material_indices[~reported]).tolist()
    require(measured_material not in missing_slots and len(missing_slots) == int(np.any(~reported)),
            "Measured and unknown reflectance share the same material.")
    material = mesh.materials[measured_material]
    output_node, = [node for node in material.node_tree.nodes if node.type == "OUTPUT_MATERIAL" and node.is_active_output]
    diffuse = output_node.inputs["Surface"].links[0].from_node
    vertex_color = diffuse.inputs["Color"].links[0].from_node
    layer = mesh.color_attributes[vertex_color.layer_name]
    require(diffuse.type == "BSDF_DIFFUSE" and vertex_color.type == "VERTEX_COLOR"
            and layer.domain == "CORNER" and layer.data_type == "FLOAT_COLOR", "Unexpected reflectance shader.")
    rgb = mesh_values(layer.data, "color", count * 12, np.float32).reshape(count, 3, 4)
    require(np.all(rgb[:, :, :3] == reflectance[:, None, None]), "Rendered corner color differs from face albedo.")
    for index in missing_slots:
        nodes = mesh.materials[index].node_tree.nodes
        shader = next(n for n in nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"].links[0].from_node
        fill = shader.inputs["Color"]
        r, g, b, _ = fill.default_value
        require(not fill.is_linked and r == g == b and r > reflectance[reported].max(),
                "Unreported reflectance needs a distinct, uniform neutral fill.")
    return {"vertices": len(vertices), "triangles": count, "volumeKm3": volume,
            "maximumSourceCentroidDifferenceKm": centroid_error, "exactFloat32AlbedoAndMaskMatch": True,
            "reportedFaces": int(reported.sum()), "reportedAreaFraction": coverage,
            "reportedMaterial": mesh.materials[measured_material].name,
            "unknownMaterials": [mesh.materials[i].name for i in missing_slots]}


def inspect_scene(scene, surface, trajectory, *, camera_moves, lamp_moves, historical, eclipsed):
    bpy.context.window.scene = scene
    sun, = [o for o in scene.objects if o.type == "LIGHT"]
    require(sun.data.type == "SUN" and scene.camera is not None and surface in scene.objects[:],
            "A scene is missing the expected camera, Sun or moon.")
    require((scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end) == (30, 1, 1, 240),
            "The scene timing changed.")
    samples = []
    epoch_direction = Vector(trajectory["sunUnitVectorInMoonFrame"])
    for frame in (1, 61, 121, 181, 241):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(graph).matrix_world
        lamp = sun.evaluated_get(graph)
        world = surface.evaluated_get(graph).matrix_world
        require(np.allclose(np.array(world), np.eye(4), rtol=0, atol=1e-7),
                "The body moves in its body-fixed scene.")
        position = camera.translation
        view = (camera.to_3x3() @ Vector((0, 0, -1))).normalized()
        require(view.dot(-position.normalized()) > .999, "The camera has drifted off the moon's center.")
        direction = (lamp.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        if historical:
            require((direction - epoch_direction).length < 2e-6, "Historical Sun direction is wrong.")
        require((lamp.data.energy == 0 if eclipsed else lamp.data.energy > 0),
                "The light energy disagrees with this inspection mode.")
        samples.append((position.copy(), direction, float(lamp.data.energy)))
    for index, (position, direction, _) in enumerate(samples):
        rotation = Matrix.Rotation(math.radians(90 * index), 3, "Z")
        cam0, sun0, _ = samples[0]
        require((position - (rotation @ cam0 if camera_moves else cam0)).length < cam0.length * 2e-6
                and (direction - (rotation @ sun0 if lamp_moves else sun0)).length < 2e-6,
                "Sampled camera or sunlight motion disagrees with the selected mode.")
    scene.frame_set(1)
    return {"scene": scene.name, "cameraOrbits": camera_moves, "lampOrbits": lamp_moves,
            "historicalSun": historical, "eclipsed": eclipsed, "sampleFrames": [1, 61, 121, 181, 241],
            "sunEnergy": samples[0][2], "loopClosurePassed": True}


def decode_samples(ffmpeg, filename):
    # Use one full RGB decode per clip to sample four quarter turns, including its viewing labels.
    selection = "+".join(f"eq(n\\,{i})" for i in (0, 60, 120, 180))
    data = subprocess.check_output([ffmpeg, "-v", "error", "-nostdin", "-i", filename, "-vf",
                                    f"select={selection}", "-fps_mode", "passthrough", "-pix_fmt", "rgb24",
                                    "-f", "rawvideo", "-"])
    return np.frombuffer(data, np.uint8).reshape(4, PREVIEW_SIZE, PREVIEW_SIZE, 3)


def image_motion(frames):
    # Sampling the central field excludes explanatory captions and frame edges.
    center = frames[:, 100:540, 100:540].astype(np.float32).mean(axis=-1)
    delta = np.abs(center - np.roll(center, -1, axis=0))
    changed = np.mean(delta > 8, axis=(1, 2))
    lit = np.mean(center > 50, axis=(1, 2))
    require(np.min(changed) > .02 and np.max(lit) > .20,
            f"Insufficient visible surface or motion in the decoded video: {changed}, {lit}.")
    return {"centerFractionChangedByMoreThan8of255": changed.tolist(),
            "centerFractionBrighterThan50of255": lit.tolist()}


def draw_sheet(body, rows, output, ffmpeg, font):
    tile = PREVIEW_SIZE // 2
    sheet = np.full((tile * 2 + 169, tile * 4 + 40, 3), (14, 19, 26), np.uint8)
    font_option = f"fontfile='{font.as_posix().replace(':', chr(92) + ':')}'" if font else "font=Sans"
    labels = []

    def label(text, size, x, y, tone="white"):
        labels.append(f"drawtext={font_option}:text='{text}':fontsize={size}:fontcolor={tone}:x={x}:y={y}")

    label(body.title(), 34, 14, 6)
    for row, (title, frames) in enumerate(rows):
        top = 75 + row * (tile + 65)
        label(title, 20, 14, top - 26, "0xbdd9e9")
        for i, frame in enumerate(frames):
            left = 8 + i * (tile + 8)
            sheet[top:top + tile, left:left + tile] = frame.reshape(tile, 2, tile, 2, 3).mean(axis=(1, 3))
            label(f"{i * 2} s", 15, left, top + tile + 2, "0xb9c5d0")
    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{sheet.shape[1]}x{sheet.shape[0]}", "-i", "-", "-vf", ",".join(labels),
                    "-frames:v", "1", str(output)], input=sheet.tobytes(), check=True)


def run(body, sources_dir, cache, output, ffmpeg, ffprobe, font):
    output.mkdir(parents=True, exist_ok=True)
    blend = Path(bpy.data.filepath)
    initial_hash = digest(blend)
    source = json.loads((sources_dir / "phase7-martian-moon-sources.json").read_bytes())["sbmt"][body]
    geometry = json.loads((sources_dir / "phase7-martian-moon-geometry.json").read_bytes())
    trajectory = geometry["moons"][body]
    surface, = [o for o in bpy.data.objects if o.get("catalog_id") == trajectory["catalogId"]]
    mesh_audit = verify_surface(surface, source, cache)
    # Include fonts/text because the eclipse and coverage legends must survive standalone reopening.
    required_paths = [path for path in bpy.utils.blend_paths(packed=False, local=False)
                      if path and path != "<builtin>"]
    require(not required_paths and not bpy.data.libraries, f"External dependencies in saved proof: {required_paths}")
    scenes = sorted(bpy.data.scenes, key=lambda scene: scene.name)
    phobos = body == "phobos"
    require(len(scenes) == (3 if phobos else 2), "Unexpected number of review scenes.")
    opening = scenes[2 if phobos else 0]
    require(bpy.context.scene == opening, "The asset reopened on the wrong inspection scene.")
    viewports = [area.spaces.active for area in bpy.context.screen.areas if area.type == "VIEW_3D"]
    require(viewports and all(v.region_3d.view_perspective == "CAMERA" and (v.shading.type == "RENDERED" or (
        v.shading.type == "MATERIAL" and v.shading.use_scene_world and v.shading.use_scene_lights
    )) for v in viewports), "The saved camera or material viewport failed to reopen.")
    inspections, clips, rows, stills = [], {}, {}, {}
    for index, scene in enumerate(scenes):
        historical, sweep = index == 0, index == 1
        eclipse = phobos and historical
        inspections.append(inspect_scene(scene, surface, trajectory, camera_moves=not sweep,
                                         lamp_moves=not historical, historical=historical, eclipsed=eclipse))
        key = "epoch-eclipse" if eclipse else "light-sweep" if sweep else "turntable"
        captions = [obj.data.body for obj in scene.objects if obj.type == "FONT" and not obj.hide_render]
        if eclipse or not phobos:
            words = " ".join(captions).casefold()
            require(("eclipse" in words if eclipse else "unreported" in words or "unknown" in words),
                    "The saved camera is missing its eclipse or unknown-coverage legend.")
        scene.render.image_settings.file_format = "PNG"
        still = output / f"{body}-{key}.png"
        scene.render.filepath = str(still)
        bpy.ops.render.render(write_still=True, scene=scene.name)
        stills[key] = {"file": still.name, "sha256": digest(still), "inFrameCaptions": captions}
        if eclipse:
            grayscale = subprocess.check_output([ffmpeg, "-v", "error", "-nostdin", "-i", still,
                "-vf", "crop=iw/3:ih/3", "-pix_fmt", "gray", "-f", "rawvideo", "-"])
            require(max(grayscale) <= 3, "The rendered historical eclipse has appreciable central illumination.")
            stills[key]["centerPeakLuma8bit"] = max(grayscale)
            continue
        with TemporaryDirectory(dir=output, prefix=".render-") as directory:
            video = output / f"{body}-{key}.mp4"
            result = render_clip(scene, Path(directory), video, ffmpeg, ffprobe)
        frames = decode_samples(ffmpeg, video)
        clips[key] = {**result, "motion": image_motion(frames)}
        rows[key] = frames
    titles = ("Illustrative lit turntable" if phobos else "Historical sunlight · camera turntable",
              "Illustrative survey light · fixed camera")
    sheet = output / f"{body}-contact-sheet.png"
    draw_sheet(body, zip(titles, (rows["turntable"], rows["light-sweep"])), sheet, ffmpeg, font)
    require(digest(blend) == initial_hash, "The authoring file changed during rendering.")
    report = {"body": body, "status": "passed", "blendSha256": initial_hash, "blenderVersion": bpy.app.version_string,
              "openingScene": opening.name, "requiredExternalFiles": required_paths, "mesh": mesh_audit,
              "epochJdTdb": geometry["julianDateTdb"], "scenes": inspections, "stills": stills, "clips": clips,
              "contactSheet": {"file": sheet.name, "sha256": digest(sheet)}, "clipSamplesPerFrame": RENDER_SAMPLES}
    (output / f"{body}-review-qa.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"REVIEW PASSED {body} {initial_hash}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("body", choices=("phobos", "deimos"))
    for name in ("sources_dir", "cache", "output"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    parser.add_argument("--ffmpeg", default=shutil.which("ffmpeg"))
    parser.add_argument("--ffprobe", default=shutil.which("ffprobe"))
    parser.add_argument("--font", type=Path, help="Optional local font for the review contact sheet.")
    run(**vars(parser.parse_args(sys.argv[sys.argv.index("--") + 1:])))
