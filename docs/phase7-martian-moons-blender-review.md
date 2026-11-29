# Phobos and Deimos in Blender

The user approved both standalone previews on November 29, 2026. Each uses the verified SBMT triangle mesh at its native review resolution, with one Blender unit per kilometer. The saved camera and scene lights survive a standalone reopen in Blender 4.4.3. Position, orientation and historical illumination share the Mars checkpoint epoch of November 26, 2026 at 00:00 TDB. [Using these surfaces in Galaxy Map](phase7-martian-moons-desktop.md)

| Local master under `asset-projects/martian-moons` | Mesh | Opening view | Additional views |
| --- | ---: | --- | --- |
| `phobos/phobos-v1-review.blend` | 786,432 triangles | Illustrative lit turntable | Survey light sweep, historical total eclipse |
| `deimos/deimos-v1-review.blend` | 196,608 triangles | Historical sunlight and camera turntable | Survey light sweep |

Open `evidence/phase7/martian-moon-previews/index.html` on the workstation to compare four eight-second clips, the separate eclipse still, the true-scale placement diagram and the Viking comparison. All five review choices loaded with network requests blocked. Inside Blender, switch views with the scene selector and press **Space** over the viewport to play or pause.

## What to look for

- **Phobos.** A conservative check across the whole body puts the entire solar disk behind Mars by at least 3.59°. Direct and ambient illumination are zero in the historical scene. Reflected light from Mars and atmospheric scattering are outside the model. The lit turntable shows the whole silhouette. The fixed-camera survey sweep brings out Stickney’s bowl, the smaller crater within it, and adjacent grooves. The Viking mosaic serves as an independent visual reference. [USGS Viking mosaic](https://astrogeology.usgs.gov/search/map/phobos_viking_global_mosaic_5m)
- **Deimos.** At the same epoch, Mars clears the solar disk by more than 155°. Reported albedo covers 62.5% of the modeled surface area. Light gray marks the remaining 37.5% in both scenes. A face mask retains which values are known. The light sweep starts on the better-observed terrain. Treat the named crater locations as approximate when comparing the modern mesh with the old Viking control. [SBMT shape and reflectance study](https://doi.org/10.1186/s40623-023-01814-7) · [NASA Deimos reference](https://science.nasa.gov/photojournal/pj-deimos/)
- **Scale.** The overview projects both centers along Mars’s north pole at a single scale. Phobos lies 9,398 km from Mars’s center and Deimos lies 23,463 km away. Locator rings make their centers legible. The inspection clips have independent camera framing. [Position and eclipse checks](phase7-martian-moon-placement.json)

## Verification

After reopening each project, the checks compared source triangles, facet order, per-face reflectance and coverage, and saved shader colors. Both projects have zero external file dependencies. All five camera and lighting setups returned to their starting transforms after one loop. All four H.264 clips decoded through all 240 frames and showed measurable motion across quarter turns. The center of the historical eclipse still peaked at 1 on an 8-bit grayscale display scale. [Build and media results](phase7-martian-moons-blender-results.json)

The two approved Blender masters and their rendered media stay on the workstation. The SBMT release page links to APL’s redistribution terms, which require written permission. The exact model and coloring labels supply no separate redistribution grant. The repository preserves the authoring and verification scripts, source identifiers, file hashes and numeric results. [SBMT releases](https://sbmt.jhuapl.edu/shared-files/) · [APL redistribution terms](https://www.jhuapl.edu/privacy) · [Placement and landmark comparison](phase7-martian-moon-placement.md)

## Reproduce the review

Run from the app repository on the workstation. Set `$out` to a new directory to keep the reviewed masters.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$out = '../evidence/phase7/moon-replay'
$src = '../assets-source/martian-moons'
$env:PYTHONPATH = @((Resolve-Path '../assets-source/catalogs/step5-dependencies').Path, (Resolve-Path '../assets-source/mars/deps').Path) -join ';'
New-Item -ItemType Directory -Force $out | Out-Null
python scripts/check_martian_moon_placement.py ../assets-source/mars $src "$out/placement.json"
python scripts/draw_martian_moon_placement.py "$out/placement.json" "$out/mars-placement.png"
python scripts/render_martian_moon_landmarks.py $src "$out/landmarks.png"
foreach ($body in @('phobos', 'deimos')) {
    $blend = "$out/$body/$body-v1-review.blend"
    & $blender --background --factory-startup --python-exit-code 1 --python scripts/build_martian_moon_review.py -- $body "$src/sbmt" $blend
    if ($LASTEXITCODE -ne 0) { throw "Build failed for $body" }
    & $blender --background --disable-autoexec $blend --python-exit-code 1 --python scripts/render_martian_moon_review.py -- $body docs "$src/sbmt" "$out/$body"
    if ($LASTEXITCODE -ne 0) { throw "Rendering failed for $body" }
}
```

The gallery template is `scripts/templates/martian-moon-review.html`. The workstation copy lives beside its two media directories and links to the two approved-source masters in `asset-projects/martian-moons`.
