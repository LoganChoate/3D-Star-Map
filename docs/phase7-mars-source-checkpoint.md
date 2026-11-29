# Phase 7 · Mars source and frame checkpoint

The data-readiness milestone was approved to proceed. At this checkpoint the historical frame and sampled source checks had passed, and the two full USGS masters were transferring. The [checkpoint receipt](phase7-mars-source-checkpoint.json) preserves that snapshot. Both downloads passed full-file verification, the Mars preview is [installed and verified](phase7-mars-desktop.md), and the follow-on [Phobos and Deimos source review](phase7-martian-moons-source-review.md) checks the moons at the same epoch.

## Verified in this checkpoint

- **Mars geometric state and fixed frame.** Reused the checked Step 5 Sun-centered Mars state at Julian date 2461370.5 TDB. NAIF SPICE and the same-epoch JPL Horizons synthetic surface axes agreed within 0.056 mm after applying Horizons’ longitude input convention. This measures agreement between the numerical references at that sample. The local scientific preview will use the corresponding fixed direction to the Sun. [NAIF pck00011 update](https://naif.jpl.nasa.gov/pipermail/spice_announce/2022-December/000153.html) · [JPL Horizons API](https://ssd-api.jpl.nasa.gov/doc/horizons.html)
- **Grayscale map, terrain and datum.** The provider’s byte ranges identify a 4,247,470,869-byte Viking mosaic and a 2,125,771,142-byte MOLA DEM. The GeoTIFF metadata identifies both as east-positive simple cylindrical rasters. The MOLA TIFF extends slightly beyond the nominal angular grid. The derivative calculates a fractional-pixel window at the stated global extent. The retained 4-pixels-per-degree PDS areoid uses signed big-endian samples plus a 3,396,000 m radius offset. The review geometry will add MOLA areoid-relative elevation to those resampled radii. [Viking grayscale product](https://astrogeology.usgs.gov/search/map/viking_mdim2_1_grayscale_global_mosaic_232m) · [MOLA elevation product](https://astrogeology.usgs.gov/search/map/mars_mgs_mola_dem_463m) · [PDS MEGDR data and labels](https://pds-geosciences.wustl.edu/missions/mgs/megdr.html)
- **Landmark orientation.** Two pinned MOLA byte ranges cover the published Olympus Mons and Gale coordinates. The Olympus window reached **20,566 m** relative to the areoid, versus **−2,799 m** at the reflected longitude control. The Gale window reached **−4,512 m**. These measurements check sign and orientation in the sampled terrain. [IAU Gazetteer · Olympus Mons](https://planetarynames.wr.usgs.gov/Feature/4453) · [IAU Gazetteer · Gale](https://planetarynames.wr.usgs.gov/Feature/2071)
- **Moons.** Phobos and Deimos have separate pinned catalog identities and JPL physical records. Their direct and composed Mars-system position samples agree within 0.060 mm at the selected historical epoch. Their dossiers retain this epoch and the Mars-centered ICRF state. Shape and surface sources, and body-fixed orientation and placement review, are still pending for both moons. [JPL planetary satellite ephemerides](https://ssd.jpl.nasa.gov/sats/ephem/)

## Local workflow and review

The local pipeline checks the length and pinned content version of each resumable byte range. It compares the complete object with the archive’s multipart ETag and records SHA-256 before accepting a master. Original maps and transfer state are in `assets-source/mars`. The Blender output path is `asset-projects/mars/mars-v1-review.blend`. It opens two views for review. One uses historical sunlight with a turntable, and the other uses an illustrative survey light sweep.

The mesh and animation smoke test in Blender 4.4.3 used a synthetic surface to check closed geometry, texture packing and the review rigs. The production pipeline starts the real Blender build after both full masters and registered derivatives pass. Visual review, desktop scene integration and installed acceptance remain separate pending Phase 7 checks.

From the app repository root, use the validated local source directory and Blender executable to resume the same pipeline if needed.

```powershell
python scripts/run_mars_review_pipeline.py ../assets-source/mars ../asset-projects/mars ../evidence/phase7/mars-pilot 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
```
