# Phobos and Deimos in Galaxy Map

The user approved both installed close-ups in Galaxy Map 1.7.0 on November 29, 2026. This completes the workstation review for Phobos and Deimos. The earlier Blender preview approval and the automated offline checks are recorded separately. [Blender review](phase7-martian-moons-blender-review.md) · [Desktop verification and approval](phase7-martian-moons-desktop-results.json)

Launch **3D Star Map Explorer**, choose **Solar System**, and open **Mars**. Choose **Explore Phobos** or **Explore Deimos** in the details pane. To select a moon directly on the map, choose **Mars & moons** and click its marker. You can also search for either moon by name. The catalog records and narration text work offline.

## Inspect the surfaces

- **Phobos** opens on the approved lit turntable in Artistic mode. Play the turntable to keep the inspection light with the camera, or play the light sweep to hold the camera still. Scientific mode shows the total eclipse at the close-up epoch. The scene models direct sunlight, with no modeled Mars-shine or atmospheric scattering.
- **Deimos** opens in Scientific mode. Its camera turntable uses fixed historical sunlight. Artistic mode offers the fixed-camera light sweep. Light gray identifies the 37.5% of modeled area with missing reflectance. The underlying file preserves a mask for every facet.
- **Placement and dates.** Both map positions use the same heliocentric ecliptic frame and JD 2451545.0 TDB as the other Solar System markers. At the map epoch, Phobos and Deimos were 9,514.498 km and 23,450.473 km from Mars’s center. Both close-ups use the separately labeled November 26, 2026 lighting epoch. [Map position verification](phase7-martian-moons-map-epoch.json) · [Lighting and placement](phase7-martian-moon-placement.md)

## Local assets and distribution

On Windows the two approved runtime files are `%LOCALAPPDATA%\Galaxy Map\surface-library\v1\phobos.surface` and `deimos.surface` in the same directory. They are read on demand and verified against the size and SHA-256 of each approved export. If a file is missing, the app keeps its catalog record and narration available. The inspector offers a retry after the file is added.

The [SBMT product listing](https://sbmt.jhuapl.edu/shared-files/) links its legal notice to APL’s written-permission requirement for redistribution. The Phobos v004 and Deimos v002 labels provide no separate license permitting distribution of the OBJ and coloring tables. The paper’s article license does not establish permission for these separate data files. This checkpoint therefore keeps both the scientific and artistic surfaces, source archives, authoring masters and model-derived media on the workstation. The installer and repository carry the application, ephemerides, attribution, metadata and hashes. [APL redistribution terms](https://www.jhuapl.edu/privacy) · [SBMT terms](https://sbmt.jhuapl.edu/Terms-and-Conditions.php) · [Ernst et al.](https://doi.org/10.1186/s40623-023-01814-7)

For future redistribution, the NASA catalog lists the Thomas V2 dataset for both moons and Gaskell’s Phobos model as public-domain alternatives. Their geometries are separate products. Switching would require fresh visual review and a suitable source for surface reflectance. [NASA Thomas dataset](https://data.nasa.gov/dataset/small-body-shape-models-v2-0-36868) · [NASA Gaskell dataset](https://data.nasa.gov/dataset/gaskell-phobos-shape-model-v1-0-9a887)

## Reproduce the checkpoint

The approved masters and the review media live in the workspace beside the app repository. Run the exporter from the repository root. Write regenerations into a separate local folder and compare the resulting file hashes with the shipped descriptors.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$assets = '../asset-projects/martian-moons'
$output = '../evidence/phase7/moon-export-replay'
New-Item -Path $output -ItemType Directory -Force | Out-Null
foreach ($moon in @('phobos','deimos')) {
    & $blender --background --disable-autoexec "$assets/$moon/$moon-v1-review.blend" --python-exit-code 1 --python scripts/export_martian_moon_runtime.py -- $moon $output "$output/$moon.json"
    if ($LASTEXITCODE -ne 0) { throw "Export failed for $moon" }
    $pin = (Get-Content "data/martian-moons/$moon.json" -Raw | ConvertFrom-Json).asset.sha256
    if ((Get-FileHash "$output/$moon.surface").Hash -ne $pin) { throw "Surface hash mismatch for $moon" }
}
python scripts/check_martian_moon_map_epoch.py .runtime/martian-moons-map-epoch.json
```

The installed test entry is `--verify-offline=<evidence-directory>`. Add `--verify-moon-surfaces=present` to require both local surfaces or `--verify-moon-surfaces=absent` to require catalog fallback on a machine with an empty local library. Each run opens the normal application entry with application-session networking blocked and saves its results locally.

The desktop evidence records four native map clicks for each run. The Solar System and inner-planet views select Mars. The Mars system view resolves Phobos and Deimos individually. The report also preserves historical eclipse pixels, camera and light motion, resource release, empty-library retry behavior, approved-render comparisons and package integrity. [Desktop verification results](phase7-martian-moons-desktop-results.json)
