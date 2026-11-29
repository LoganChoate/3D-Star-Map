# Mercury · Caloris Basin source review

Both camera mosaics and the elevation model cover the two intended regions. At the native terrain spacing, 0 of 4 comparisons met the image-to-terrain feature-matching criteria. At twice that spacing, 0 of 4 met them. Use these products for a regional overview. The camera records contain shadows, and individual crater-wall placement needs stronger supporting measurements before close-range relief is approved.

[![MESSENGER images and elevation for the northeastern rim and eastern interior](phase7-caloris-comparison.png)](phase7-caloris-comparison.png)

Both camera columns share one contrast stretch. The third column shows measured elevation. Notice how the large rim craters stand out under grazing sunlight and how much fine texture disappears in the terrain model. Select the figure to see the full-size comparison.

## Study regions

Mercury is the selected Phase 7 planet. This checkpoint examines the northeastern Caloris Montes rim region (171–179°E, 40–48°N) and an eastern Caloris Planitia interior window (167–175°E, 28–36°N). Both are eight degrees square, north up, in planetocentric east-positive coordinates. The IAU boundaries locate the windows. They do not provide surveyed ground control. [Caloris Montes](https://planetarynames.wr.usgs.gov/Feature/978) · [Caloris Planitia](https://planetarynames.wr.usgs.gov/Feature/979)

## Elevation and imagery

The USGS global elevation product is `MSGR_DEM_USG_SC_I_V02`. Its signed 16-bit samples encode 0.5 m per count, relative to a 2,439.4 km sphere. The 64 samples per degree give roughly 665 m between rows. East–west cell width decreases with latitude. The one-sigma-filtered V02 terrain is the version used in the MESSENGER cartographic products. Heights are interpolated from an unevenly sampled control network. Grid spacing and height precision are separate properties. [USGS product](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m) · [PDS label](https://planetarydata.jpl.nasa.gov/img/data/messenger/MDIS/MDIS/messdem_1001/DEM/GLOBAL/IMG/MSGR_DEM_USG_SC_I_V02.LBL)

| Region | Valid DEM cells | Lowest | Median | Highest |
| --- | ---: | ---: | ---: | ---: |
| Northeastern rim | 262,144 / 262,144 | −1,588.5 m | +248 m | +1,355 m |
| Eastern interior | 262,144 / 262,144 | −1,328 m | +12 m | +1,417.5 m |

The GeoTIFF and independently encoded PDS image agreed on 3,072 control samples across six rows. Their pixel-center coordinates agreed within 1.1 × 10⁻¹²° at the tested corners. This checks encoding and projection arithmetic for the same underlying terrain. The byte ranges and hashes used for local replay are recorded in the [elevation receipt](phase7-caloris-elevation.json).

The camera products are the morphology basemap (BDR) and the low-incidence basemap (LOI), using H04NE2 and H04SE2 for each collection. They encode photometrically normalized relative reflectance near 750 nm. BDR brings out relief. LOI gives a useful second view of surface markings under generally higher sunlight. Both contain acquired lighting. Use the single-band values as grayscale and identify any display contrast stretch. [PDS morphology collection](https://pds.nasa.gov/ds-view/pds/viewProfile.jsp?dsid=MESS-H-MDIS-5-RDR-BDR-V1.0) · [PDS low-incidence collection](https://pds.nasa.gov/ds-view/pds/viewProfile.jsp?dsid=MESS-H-MDIS-5-RDR-LOI-V1.0)

## Where the camera pixels land

Three records place the first image pixel at slightly different coordinates. The mission supplied a full-resolution browse image for each science tile with the same dimensions, scale and projection. Its accompanying transform reproduces the original geographic edges, so we use that transform with the original science values. The pixel-center formula in the mission's projection catalog lands half a native pixel northwest of that choice. The PDS4 Cartesian corner lands one native pixel northwest. The full spread is about 166 m along each projected axis, or 235 m diagonally in the tile plane. Carry this uncertainty into any close-up. The terrain sampling is too coarse to settle this difference. [Mission imaging specification](https://planetarydata.jpl.nasa.gov/img/data/messenger/msgrmds_7201/DOCUMENT/MDIS_CDR_RDRSIS.HTM) · [Morphology projection catalog](https://d29bxnxiw0kjau.cloudfront.net/MSGRMDS_4001/CATALOG/BDR_MAP.CAT) · [Low-incidence projection catalog](https://d29bxnxiw0kjau.cloudfront.net/MSGRMDS_7201/CATALOG/LOI_MAP.CAT) · [Archive release notes](https://d29bxnxiw0kjau.cloudfront.net/MSGRMDS_4001/ERRATA.TXT)

The imagery spans two native map tiles whose standard parallels differ. Each tile is converted separately to the common longitude grid. Four rectified camera samples fit along each dimension of a terrain cell. A four-to-one sampling ratio does not imply that terrain details at the finer scale were measured.

## Redistribution and credits

NASA lists the exact BDR, LOI and elevation collections as U.S. public domain. For each collection, a duplicate portal record omits the license and another links to U.S. government works. The records were matched on the PDS dataset ID. NASA's fallback for unmarked NASA-led mission data is CC0. The three USGS listings specify unrestricted access and ask users to cite the authors. We also checked the four original camera labels, their four PDS4 counterparts and the DEM label for a separate restriction. These records support distribution of the sampled science data and clearly credited derivatives in Galaxy Map. [BDR record](https://data.nasa.gov/dataset/messenger-mdis-map-projected-basemap-rdr-v1-0-c808b) · [LOI record](https://data.nasa.gov/dataset/mess-mdis-map-proj-low-incidence-angle-basemap-rdr-v1-0-832d6) · [DEM record](https://data.nasa.gov/dataset/messenger-mercury-mdis-level-5-dem-v1-0) · [NASA license policy](https://science.data.nasa.gov/about/license) · [Rights and label crosswalk](phase7-caloris-redistribution.json)

- **Imagery.** Applied Coherent Technology Corporation and the NASA MESSENGER team, Johns Hopkins University Applied Physics Laboratory, Arizona State University and Carnegie Institution for Science. Identify the native camera product version 2 and its tile IDs. The USGS 8-bit mosaic listings refer to their own edition 1 display products. [USGS BDR](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_global_basemap_bdr_166m) · [USGS LOI](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m)
- **Elevation.** Kris J. Becker and colleagues, USGS Astrogeology Science Center and MESSENGER collaborators. Cite the product ID and version, the local crop, and any display or relief processing. [USGS DEM](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m)

## Observed feature alignment

Within each camera–terrain pair, the test looked for corresponding terrain features in 16 areas. It required at least eight distinguishable matches, a median offset of at most two terrain cells and at least 75% of distinguishable matches within three cells. The 64/° grid has about 665 m between rows. The 32/° grid has about 1.33 km between rows. Longitude spacing decreases with latitude.

| Region | Image | Valid pixels | Sampled incidence | Matches at 64/° | Matches at 32/° | Native-grid result |
| --- | --- | --- | --- | --- | --- | --- |
| Northeastern rim | Morphology | 4,194,246 | 82.9–85.3° | 2/16 | 4/16 | Inconclusive |
| Northeastern rim | Low incidence | 4,194,304 | 42.4–46.7° | 1/16 | 4/16 | Inconclusive |
| Eastern interior | Morphology | 4,194,299 | 73.1–83.3° | 1/16 | 4/16 | Inconclusive |
| Eastern interior | Low incidence | 4,194,304 | 32.2–36.9° | 0/16 | 5/16 | Inconclusive |

Each camera window contains 4,194,304 pixels. Incidence is the angle from the surface normal. The angle range uses four samples from each camera product in each region. A higher incidence corresponds to more grazing sunlight.

The known-shift controls recovered their injected shift in every informative tile. None of the wrong-location controls met the alignment criteria. A weak match gives no reliable correction to apply. Shadows, surface markings and the terrain model’s effective resolution can all influence the result. Both map families use MESSENGER mapping control, which limits this comparison to relative agreement. [Camera measurements](phase7-caloris-imagery.json) · [Terrain feature tests](phase7-caloris-alignment.json)

In a separate image-to-image test, 30 of 32 sampled lines in the USGS global mosaics favored the producer’s pixel origin over both other archive conventions by the specified correlation margin. On 30 lines the producer origin was also the best of all tested offsets. This cross-check uses separate renderings of the same mission imagery. It supports relative placement of the photographs. [Image origin comparisons](phase7-caloris-mosaic-origin.json)

## A named crater in the test area

At the catalogued center of Ailey, a 23 km crater, the terrain model puts the median rim band 652 m above the inner band after removing the local plains slope. All 12 sectors show the rim above the interior. The camera images vary more with illumination. The rim’s brightness contrast exceeded the surrounding plains in 3 of 12 sectors in the morphology mosaic and 7 of 12 in the low-incidence mosaic. Ailey is recognizable in the elevation map, but this feature does not establish a precise camera-to-terrain offset. [IAU Ailey record](https://planetarynames.wr.usgs.gov/Feature/14953)

## Review boundary

For a regional Blender proof, preserve the measured elevations and use gentle lighting with the source grayscale imagery. A new shadow cast over an existing photographed shadow can make the relief look displaced. The next decision is whether to begin that proof.
