# Mercury globe and Caloris review

The user approved the globe orbit and the Caloris scenes after reviewing them in Blender. The approved master is the reference for the desktop Mercury close-up.

The standalone Mercury file opens on the full planet with the two Caloris review windows outlined. Press **Space** over the viewport to play the 24-second orbit. Use the scene selector to move between the globe, the northeastern rim and Ailey, and the eastern basin interior. The regional terrain-lighting scenes and Caloris locator are also included.

The global USGS mosaic is an eight-bit display rendition near 750 nm. The preview uses it in grayscale and uses blue-gray for missing imagery. The comparison footage uses illustrative lighting. The Caloris scenes retain their calibrated texture crops, measured geometry, and the camera and lighting approved at regional review.

The globe’s broad terrain uses V02 at 1× relief with a 2,439.4 km reference sphere. The globe texture is packed at 8,192 × 4,096. A separate 4,096 × 2,048 derivative and both coverage masks are saved with the image derivatives in the project’s Mercury asset folder. Terrain coverage is also retained. Where terrain samples are unavailable, the vertex uses the reference radius.

The source mosaics use opposite starting meridians. The pipeline brings them into the same east-positive, planetocentric grid, with the western edge at 180°W and the northern edge at 90°N. Full-source checks compare independent saved Caloris samples and reject a 180° image shift. The mesh has a continuous antimeridian and one vertex at each pole. [Regional registration review](phase7-mercury-caloris.md) · [USGS grayscale mosaic](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m) · [USGS elevation](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m)

## Results

- Both complete USGS objects matched the archive checksums across 4,778,405,664 downloaded bytes. The reference comparison matched 30,720 image samples and all 524,288 regional elevations. Image data cover 94.64% of source pixels. All coarse terrain blocks contain elevation data.
- The 86 MB packed master is saved as `asset-projects/mercury/globe/mercury-v1-review.blend`. It reopened in Blender 4.4.3 with online access disabled. Its 523,266 vertices passed the sampled angular and elevation checks. The scene starts on Caloris, with the full limb within the frame.
- The workstation reached the opening scene in 1.82 s from process launch. The five-second material-preview sample reached 29.8 fps at 1.26 GiB peak process memory. The dashboard orbit decoded all 80 frames and showed motion in every frame. [Full verification record](phase7-mercury-globe-results.json)

## Workstation reproduction

Run from the app repository. Keep the approved regional master as a separate file. Use a new output path when replaying a completed review.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$cache = '../assets-source/mercury'
$master = '../asset-projects/mercury/caloris/caloris-v1-review.blend'
$replay = '../evidence/phase7/mercury-globe/replay'
python scripts/fetch_mercury_globe.py "$cache/globe"
if ($LASTEXITCODE -ne 0) { throw 'Download verification failed' }
python scripts/prepare_mercury_globe.py $cache "$replay/derivatives"
if ($LASTEXITCODE -ne 0) { throw 'Globe derivatives failed' }
& $blender --background --offline-mode --disable-autoexec $master --python-exit-code 1 --python scripts/build_mercury_globe.py -- "$replay/derivatives" "$replay/mercury-globe.blend"
if ($LASTEXITCODE -ne 0) { throw 'Globe authoring failed' }
& $blender --background --offline-mode --disable-autoexec "$replay/mercury-globe.blend" --python-exit-code 1 --python scripts/verify_mercury_globe.py -- "$replay/derivatives" "$replay/results"
```

The source receipt and GitHub checkpoint preserve the archive hashes, geometry verification and workstation measurements. The private dashboard carries the still and opening eight seconds of the orbit. [Private globe review](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/evidence/phase7-mercury-globe.html)

## Next desktop checkpoint

1. Export an offline globe using the 4,096 × 2,048 texture, 1× V02 relief and coverage mask. Compare the result with the approved Blender opening pose and 24-second orbit. Preserve the two geographic Caloris outlines.
2. Open the globe through Solar System → Mercury using its existing catalog identity and the shared inspection controls. Offer the globe and both Caloris regions through a view selector. Load local terrain for the selected region as needed. Distinguish the photographic surface from the illustrative light sweep and explain the crater-scale registration limit in the Mercury dossier.
3. Install and verify the desktop build on the workstation. Test offline opening, the orbit and light sweep, accessibility and reduced motion, region switching and return to the globe, memory release under repeat navigation, and existing Sun, Earth, Moon, Mars and moon views. Record the installed results on the private dashboard and return to the user for live review.
