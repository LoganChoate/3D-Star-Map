# Mercury in Blender

## Regional review

The packed workstation master is `asset-projects/mercury/caloris/caloris-v1-review.blend` (35,613,172 bytes, SHA-256 `11dd00b243fb4f5c1196ef4d7f86ec8639eb5c6f02aea52b5c008e6de430073d`). It reopened offline in Blender 4.4.3 on **01 Caloris Rim and Ailey**, in camera view with material shading. The opening camera places Ailey about 70% across and 59% up the frame.

All 8,388,608 packed grayscale samples exactly reproduced the 16-bit display conversion from the two source images. All 524,288 mesh heights agreed with the input terrain to within 0.0014 m. This measures the precision of the Blender conversion. The science source retains its original sampling and registration uncertainty. The project includes two textured camera orbits, two neutral terrain lighting sweeps, and a fifth scene with the locator.

Start with the northeastern Caloris rim (171–179°E, 40–48°N) and then switch to the eastern basin interior (167–175°E, 28–36°N). These are two separate measured windows. The locator shows their positions on the named Caloris landforms.

Each window uses its own 2,048 × 2,048 MESSENGER low-incidence image and 512 × 512 USGS V02 elevation grid. The coordinates are east-positive and planetocentric. The intended relief scale is 1× relative to a sphere of radius 2,439.4 km. The image is monochrome brightness near 750 nm and contains observed shadows. A neutral-gray terrain view makes it possible to inspect the measured slopes under a moving light. At Ailey, a 23 km crater, the median rim band rises about 652 m above the inner band after removing the regional slope. Individual crater-wall registration remains uncertain. [Source and alignment review](phase7-mercury-caloris.md)

### Review sequence

1. Open the textured rim scene and play the camera orbit. Inspect Ailey in the northeastern part of the window.
2. Switch to the eastern interior to compare the smoother plains under the same display treatment.
3. Switch to the terrain-light scenes to inspect the underlying elevations. Use the locator to relate the two windows to Caloris.

The camera orbit in Blender runs for eight seconds. The dashboard clip captures the first four seconds as 60 distinct EEVEE frames at 15 fps, 720 × 480 pixels. The full clip decoded successfully and the master’s file hash remained unchanged during rendering. [Dashboard still and orbit](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/evidence/phase7-caloris-blender.html) · [Numeric checks and media hashes](phase7-caloris-blender-results.json)

### Reproduce on the workstation

From the app repository, run the builder against the retained Caloris source cache. Choose a new output filename to preserve the reviewed master. The independent verification runs Blender offline and expects FFmpeg and FFprobe on the workstation path.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$replay = '../evidence/phase7/caloris-review/replay/caloris-v1-review.blend'
& $blender --background --offline-mode --factory-startup --python-exit-code 1 --python scripts/build_caloris_review.py -- ../assets-source/mercury/caloris $replay
if ($LASTEXITCODE -ne 0) { throw 'Caloris build failed' }
& $blender --background --offline-mode --disable-autoexec $replay --python-exit-code 1 --python scripts/verify_caloris_review.py -- --replay-directory ../evidence/phase7/caloris-review/replay
```

## After regional approval

The next Blender checkpoint is a rotating Mercury globe with a Caloris locator and separate selectable regional views. The full low-incidence grayscale mosaic and V02 elevation grid total 4.78 GB. Acquire them with resumable downloads, log progress at 50%, 75% and 100%, verify the inputs, and retain coverage masks. Derive an 8,192 × 4,096 global texture and a 4,096 × 2,048 lighter version.

The global mosaic starts at 180°W and the elevation grid at 0°E. Map each by the geographic coordinates of its pixel centers. Verify both poles, the longitude seam, Ailey and both regional boundaries. Measure file-open time, peak memory and orbit playback on the workstation before submitting the globe for review. [USGS global imagery](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m) · [USGS elevation](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m)
