# Mercury in Blender

## Regional review

Start with the northeastern Caloris rim (171–179°E, 40–48°N) and then switch to the eastern basin interior (167–175°E, 28–36°N). These are two separate measured windows. The locator shows their positions on the named Caloris landforms.

Each window uses its own 2,048 × 2,048 MESSENGER low-incidence image and 512 × 512 USGS V02 elevation grid. The coordinates are east-positive and planetocentric. The intended relief scale is 1× relative to a sphere of radius 2,439.4 km. The image is monochrome brightness near 750 nm and contains observed shadows. A neutral-gray terrain view makes it possible to inspect the measured slopes under a moving light. At Ailey, a 23 km crater, the median rim band rises about 652 m above the inner band after removing the regional slope. Individual crater-wall registration remains uncertain. [Source and alignment review](phase7-mercury-caloris.md)

### Review sequence

1. Open the textured rim scene and play the camera orbit. Inspect Ailey in the northeastern part of the window.
2. Switch to the eastern interior to compare the smoother plains under the same display treatment.
3. Switch to the terrain-light scenes to inspect the underlying elevations. Use the locator to relate the two windows to Caloris.

## After regional approval

The next Blender checkpoint is a rotating Mercury globe with a Caloris locator and separate selectable regional views. The full low-incidence grayscale mosaic and V02 elevation grid total 4.78 GB. Acquire them with resumable downloads, log progress at 50%, 75% and 100%, verify the inputs, and retain coverage masks. Derive an 8,192 × 4,096 global texture and a 4,096 × 2,048 lighter version.

The global mosaic starts at 180°W and the elevation grid at 0°E. Map each by the geographic coordinates of its pixel centers. Verify both poles, the longitude seam, Ailey and both regional boundaries. Measure file-open time, peak memory and orbit playback on the workstation before submitting the globe for review. [USGS global imagery](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m) · [USGS elevation](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m)
