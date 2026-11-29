"""Build one self-contained Mars moon review using its pinned, local SBMT products.

Run in Blender 4.4 with --background --factory-startup --python-exit-code 1
--python scripts/build_martian_moon_review.py -- BODY SBMT_CACHE OUTPUT.blend.
"""

import argparse
import csv
from io import TextIOWrapper
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bpy
from mathutils import Vector
import numpy as np

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from build_mars_review import actor, configure
from catalog_acquire import digest, verified_input, write_json


DOCS = SCRIPTS.parent / "docs"
ALBEDO = "SBMT relative albedo"
COVERAGE = "Reflectance reported"
SHADER_COLOR = "Linear grayscale per facet"
NO_DATA_GRAY = .18


def read_surface(cache, source):
    receipts = {row["name"].split("-")[-1]: row for row in source["receipts"]}
    files = {kind: verified_input(cache, row) for kind, row in receipts.items()}
    geometry, colors = source["geometry"], source["coloring"]
    vertices = np.empty((geometry["vertices"], 3), np.float64)
    triangles = np.empty((geometry["triangles"], 3), np.int32)
    vi, fi = 0, 0
    with ZipFile(files["shape"]) as archive, archive.open(geometry["filename"]) as stream:
        for line in stream:
            fields = line.split()
            if not fields or fields[0].startswith(b"#"):
                continue
            if fields[0] == b"v":
                vertices[vi] = fields[1:]
                vi += 1
            elif fields[0] == b"f":
                triangles[fi] = [int(field.split(b"/", 1)[0]) - 1 for field in fields[1:]]
                fi += 1
            else:
                raise ValueError(f"Unexpected OBJ record {fields[0]!r}.")
    if (vi, fi) != (len(vertices), len(triangles)) or triangles.min() < 0 or triangles.max() >= vi:
        raise ValueError("Mesh differs from the verified counts or index range.")

    with ZipFile(files["coloring"]) as archive, archive.open(colors["filename"]) as raw:
        with TextIOWrapper(raw, encoding="utf-8-sig") as stream:
            header = [v.strip() for v in next(csv.reader([next(stream)]))]
            units = [v.strip() for v in next(csv.reader([next(stream)]))]
            fields = [header.index(k) for k in ("X", "Y", "Z", "Albedo")]
            if any(units[i] != "km" for i in fields[:3]):
                raise ValueError("Unexpected facet centroid units.")
            table = np.loadtxt(stream, delimiter=",", usecols=fields)
    if table.shape != (fi, 4) or not np.allclose(
        table[:, :3], vertices[triangles].mean(axis=1), rtol=0, atol=1e-9
    ):
        raise ValueError("SBMT facet centers do not match the OBJ triangle order.")
    albedo = table[:, 3]
    valid = np.isfinite(albedo) & (albedo >= 0)
    if valid.sum() != colors["finiteAlbedoRows"] or not np.allclose(
        [albedo[valid].min(), albedo[valid].max()], colors["relativeAlbedoRange"], rtol=0, atol=1e-10
    ):
        raise ValueError("Facet albedo differs from the source review.")
    return vertices.astype(np.float32), triangles, np.where(valid, albedo, 0).astype(np.float32), valid


def make_material(name, *, measured):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    shader = nodes.new("ShaderNodeBsdfDiffuse")
    shader.label = "Diffuse grayscale under scene light"
    shader.inputs["Roughness"].default_value = 0
    if measured:
        data = nodes.new("ShaderNodeVertexColor")
        data.layer_name = SHADER_COLOR
        data.label = "One linear SBMT value per triangle"
        data.location = (-240, 0)
        links.new(data.outputs["Color"], shader.inputs["Color"])
    else:
        shader.inputs["Color"].default_value = (NO_DATA_GRAY,) * 3 + (1,)
        shader.label = "Unreported reflectance · illustrative light gray"
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (280, 0)
    links.new(shader.outputs[0], output.inputs["Surface"])
    return mat


def make_surface(body, source, frame, xyz, faces, albedo, valid):
    mesh = bpy.data.meshes.new(body.title() + " · SBMT shape in km")
    mesh.vertices.add(len(xyz))
    mesh.vertices.foreach_set("co", xyz.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=np.bool_))
    mesh.update(calc_edges=True)
    if mesh.validate():
        raise ValueError("Blender had to repair the source mesh.")
    mesh.attributes.new(ALBEDO, "FLOAT", "FACE").data.foreach_set("value", albedo)
    mesh.attributes.new(COVERAGE, "BOOLEAN", "FACE").data.foreach_set("value", valid)
    # Equal linear RGB at all three corners preserves discontinuities across facets.
    rgba = np.ones((len(faces), 3, 4), np.float32)
    rgba[:, :, :3] = albedo[:, None, None]
    mesh.color_attributes.new(name=SHADER_COLOR, type="FLOAT_COLOR", domain="CORNER").data.foreach_set(
        "color", rgba.ravel()
    )
    mesh.materials.append(make_material("Reported SBMT reflectance", measured=True))
    if not valid.all():
        mesh.materials.append(make_material("Unknown reflectance · neutral fill", measured=False))
        mesh.polygons.foreach_set("material_index", (~valid).astype(np.int32))
    surface = bpy.data.objects.new(body.title() + " · SBMT surface", mesh)
    surface["catalog_id"] = frame["catalogId"]
    surface["shape_product"] = source["geometry"]["filename"]
    surface["coloring_product"] = source["coloring"]["filename"]
    surface["registration"] = "Body-fixed source xyz in km. +X prime meridian, +Y east, +Z north."
    surface["reported_albedo_area_fraction"] = source["coloring"]["finiteAlbedoSurfaceFraction"]
    return surface


def caption(scene, camera, message):
    font = bpy.data.curves.new("Review annotation", "FONT")
    font.body = message
    font.align_x = "CENTER"
    font.size = .0245 * camera.data.ortho_scale
    font.align_y = "CENTER"
    label = actor(scene, "Review annotation", font)
    label.parent = camera
    label.location = (0, -.445 * camera.data.ortho_scale, -1)
    mat = bpy.data.materials.get("Camera annotation · neutral white")
    if mat is None:
        mat = bpy.data.materials.new("Camera annotation · neutral white")
        mat.use_nodes = True
        shader = mat.node_tree.nodes.new("ShaderNodeEmission")
        mat.node_tree.links.new(shader.outputs[0], mat.node_tree.nodes["Material Output"].inputs["Surface"])
    font.materials.append(mat)


def look_from(direction):
    return (-Vector(direction)).to_track_quat("-Z", "Y").to_euler()


def setup_scene(scene, surface, frame, radius, body, mode, eclipse):
    survey = mode == "survey"
    solar = Vector(frame["sunUnitVectorInMoonFrame"])
    configure(scene, surface, solar, survey=survey)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1000
    scene.unit_settings.length_unit = "KILOMETERS"
    scene.view_settings.exposure = .85
    scene.eevee.taa_render_samples = 16
    background = scene.world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = (0, 0, 0, 1)
    background.inputs["Strength"].default_value = 0
    camera = scene.camera
    sun, = [o for o in scene.objects if o.type == "LIGHT"]
    # Camera directions face the historical Stickney region and the named
    # Deimos crater hemisphere respectively in the survey inspections.
    landmark = Vector((.66, -.75, .15) if body == "phobos" else (1, -.10, .30)).normalized()
    start = (solar + Vector((.10, .46, .20))).normalized() if mode == "historical" and not eclipse else landmark
    camera.data.ortho_scale = 2.45 * radius
    camera.location = start * radius * 5
    camera.data.clip_end = radius * 12
    camera.rotation_euler = look_from(start)
    direction = solar if mode == "historical" else Vector((.91, -.15, .38) if body == "phobos" else (.61, -.68, .4))
    sun.rotation_euler = look_from(direction)
    sun.data.energy = 0 if mode == "historical" and eclipse else 4
    scene["solar_visibility_at_epoch"] = "total-eclipse" if eclipse else "sunlit"
    scene["animation"] = "Eight seconds of inspection at one epoch. Body position and orientation are fixed."
    if mode == "historical":
        scene["lighting"] = "Historical Sun direction. Relative display exposure."
        if eclipse:
            scene["lighting"] = "Total solar eclipse by Mars. Direct sunlight and ambient fill are zero. Mars-shine omitted."
    else:
        scene["lighting"] = "Illustrative inspection light. Brightness and direction are chosen for relief."
    if mode == "turntable":
        sun.parent = camera.parent
        camera.parent.name = "Inspection camera and offset light turntable"
    if body == "deimos":
        caption(scene, camera, "Light gray fill marks unreported reflectance (37.5% of surface).")
    elif mode == "historical":
        caption(scene, camera, "Total eclipse by Mars  /  Direct sunlight is blocked.")
    else:
        caption(scene, camera, "Illustrative light sweep" if survey else "Illustrative lit turntable")
    scene.frame_set(1)


def build(body, cache, output):
    sources = json.loads((DOCS / "phase7-martian-moon-sources.json").read_bytes())
    frames = json.loads((DOCS / "phase7-martian-moon-geometry.json").read_bytes())
    placement = json.loads((DOCS / "phase7-martian-moon-placement.json").read_bytes())
    source, frame = sources["sbmt"][body], frames["moons"][body]
    if any(row["status"] != "passed" for row in (sources, source, frames, frame, placement)):
        raise ValueError("Source, placement and orientation must pass before authoring.")
    if (placement["modelReceiptSha256"] != digest(DOCS / "phase7-martian-moon-sources.json")
            or placement["geometryReceiptSha256"] != digest(DOCS / "phase7-martian-moon-geometry.json")
            or placement["moons"][body]["catalogId"] != frame["catalogId"]
            or float(placement["julianDateTdb"]) != float(frames["julianDateTdb"])):
        raise ValueError("Placement does not describe this release, body and lighting epoch.")
    visibility = placement["moons"][body]["solarVisibility"]
    if visibility not in ("total-eclipse", "sunlit"):
        raise ValueError(f"Unsupported sunlight state {visibility}.")
    xyz, faces, albedo, valid = read_surface(cache, source)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    surface = make_surface(body, source, frame, xyz, faces, albedo, valid)
    surface["epoch_tdb_jd"] = float(frames["julianDateTdb"])
    radius = float(np.linalg.norm(xyz, axis=1).max())
    title = body.title()
    science = bpy.context.scene
    science.name = f"01 {title} · historical sunlight and turntable"
    survey = bpy.data.scenes.new(f"02 {title} · illustrative survey light")
    scenes = [(science, "historical"), (survey, "survey")]
    if visibility == "total-eclipse":
        scenes.append((bpy.data.scenes.new(f"03 {title} · illustrative lit turntable"), "turntable"))
    for scene, mode in scenes:
        setup_scene(scene, surface, frame, radius, body, mode, visibility == "total-eclipse")
    initial = scenes[-1][0] if visibility == "total-eclipse" else science
    bpy.context.window.scene = initial
    guide = bpy.data.texts.new("How to inspect this moon")
    guide.write(f"{title}  |  Galaxy Map local visual proof\n\n"
                "Space plays the current eight-second inspection. Use the scene selector for other views. "
                "The historical lighting direction is fixed at JD " + str(frames["julianDateTdb"]) + " TDB. "
                "Survey lighting reveals relief. The moon stays fixed as a camera or light moves.\n\n"
                f"{source['geometry']['filename']}\n{source['coloring']['filename']}\n"
                "Ernst et al., doi:10.1186/s40623-023-01814-7. Shape and relative albedo from SBMT. "
                "One Blender unit equals one kilometer. Linear grayscale surface values feed a diffuse shader. "
                "Exposure aids visual inspection. Reflectance coverage describes entries in the facet table.\n\n"
                + ("Phobos was fully eclipsed by Mars. The historical scene uses zero direct and ambient light. "
                   "The illuminated scenes use illustrative inspection lights."
                   if visibility == "total-eclipse" else
                   "Deimos was sunlit. Its lighter gray coverage fill labels 37.5% of the surface where the "
                   "source reports no albedo. Select the unknown-reflectance material to inspect its faces."))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                # Blender 4.4 restores RENDERED to SOLID on reopen. Material
                # Preview preserves the shader, our actual lamps and black world.
                space.shading.type = "MATERIAL"
                space.shading.use_scene_lights = True
                space.shading.use_scene_world = True
                space.overlay.show_overlays = False
            elif area.type == "TEXT_EDITOR":
                area.spaces.active.text = guide
    opening_name = initial.name
    completed_scenes = [scene.name for scene, mode in scenes]
    output = output.resolve()
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        staged = Path(folder) / output.name
        bpy.ops.wm.save_as_mainfile(filepath=str(staged), compress=True)
        bpy.ops.wm.open_mainfile(filepath=str(staged))
        view, = [a.spaces.active for a in bpy.context.window.screen.areas if a.type == "VIEW_3D"]
        if not (bpy.context.scene.name == opening_name and view.shading.type == "MATERIAL"
                and view.shading.use_scene_lights and view.shading.use_scene_world
                and view.region_3d.view_perspective == "CAMERA" and not bpy.utils.blend_paths(absolute=True, packed=True)):
            raise ValueError("Standalone project failed its opening view or external dependency check.")
        mesh, = bpy.data.meshes
        positions = np.empty_like(xyz)
        mesh.vertices.foreach_get("co", positions.ravel())
        corner_verts = np.empty_like(faces)
        mesh.loops.foreach_get("vertex_index", corner_verts.ravel())
        saved_albedo = np.empty_like(albedo)
        mesh.attributes[ALBEDO].data.foreach_get("value", saved_albedo)
        saved_valid = np.empty_like(valid)
        mesh.attributes[COVERAGE].data.foreach_get("value", saved_valid)
        slots = np.empty(len(valid), np.int32)
        mesh.polygons.foreach_get("material_index", slots)
        if not all(np.array_equal(a, b) for a, b in (
            (xyz, positions), (faces, corner_verts), (saved_albedo, albedo), (saved_valid, valid), (slots, ~valid)
        )):
            raise ValueError("The saved project failed its source-order or reflectance checks.")
        staged.replace(output)
    write_json(output.with_suffix(".json"), {
        "status": "passed", "body": body, "catalogId": frame["catalogId"], "file": output.name,
        "sha256": digest(output), "bytes": output.stat().st_size, "blenderVersion": bpy.app.version_string,
        "openingScene": opening_name, "scenes": completed_scenes, "frames": 240, "fps": 30,
        "julianDateTdb": frames["julianDateTdb"], "solarVisibility": visibility, "kilometersPerUnit": 1,
        "vertices": len(xyz), "triangles": len(faces), "knownReflectanceFaces": int(valid.sum()),
        "knownReflectanceAreaFraction": source["coloring"]["finiteAlbedoSurfaceFraction"],
        "sourceReceiptSha256": digest(DOCS / "phase7-martian-moon-sources.json"),
        "frameReceiptSha256": digest(DOCS / "phase7-martian-moon-geometry.json"),
        "placementReceiptSha256": digest(DOCS / "phase7-martian-moon-placement.json"),
        "reopenedStandalone": True, "openingView": "Material Preview with scene lights and world",
    })
    print(f"Saved and reopened {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("body", choices=("phobos", "deimos"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args(sys.argv[sys.argv.index("--") + 1:])))
