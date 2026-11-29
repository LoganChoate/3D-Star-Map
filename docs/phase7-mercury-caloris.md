# Mercury · Caloris Basin source review

Mercury is the selected Phase 7 planet. This checkpoint examines the northeastern Caloris Montes rim region (171–179°E, 40–48°N) and an eastern Caloris Planitia interior window (167–175°E, 28–36°N). Both are eight degrees square, north up, in planetocentric east-positive coordinates. The IAU boundaries locate the windows. They do not provide surveyed ground control. [Caloris Montes](https://planetarynames.wr.usgs.gov/Feature/978) · [Caloris Planitia](https://planetarynames.wr.usgs.gov/Feature/979)

## Elevation and imagery

The USGS global elevation product is `MSGR_DEM_USG_SC_I_V02`. Its signed 16-bit samples encode 0.5 m per count, relative to a 2,439.4 km sphere. The 64 samples per degree give roughly 665 m between rows. East–west cell width decreases with latitude. The one-sigma-filtered V02 terrain is the version used in the MESSENGER cartographic products. Heights are interpolated from an unevenly sampled control network. Grid spacing and height precision are separate properties. [USGS product](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m) · [PDS label](https://planetarydata.jpl.nasa.gov/img/data/messenger/MDIS/MDIS/messdem_1001/DEM/GLOBAL/IMG/MSGR_DEM_USG_SC_I_V02.LBL)

| Region | Valid DEM cells | Lowest | Median | Highest |
| --- | ---: | ---: | ---: | ---: |
| Northeastern rim | 262,144 / 262,144 | −1,588.5 m | +248 m | +1,355 m |
| Eastern interior | 262,144 / 262,144 | −1,328 m | +12 m | +1,417.5 m |

The GeoTIFF and independently encoded PDS image agreed on 3,072 control samples across six rows. Their pixel-center coordinates agreed within 1.1 × 10⁻¹²° at the tested corners. This checks encoding and projection arithmetic for the same underlying terrain. The byte ranges and hashes used for local replay are recorded in the [elevation receipt](phase7-caloris-elevation.json).

The camera products are the morphology basemap (BDR) and the low-incidence basemap (LOI), using H04NE2 and H04SE2 for each collection. They encode photometrically normalized relative reflectance near 750 nm. BDR brings out relief. LOI gives a useful second view of surface markings under generally higher sunlight. Both contain acquired lighting. Use the single-band values as grayscale and identify any display contrast stretch. [PDS morphology collection](https://pds.nasa.gov/ds-view/pds/viewProfile.jsp?dsid=MESS-H-MDIS-5-RDR-BDR-V1.0) · [PDS low-incidence collection](https://pds.nasa.gov/ds-view/pds/viewProfile.jsp?dsid=MESS-H-MDIS-5-RDR-LOI-V1.0)

## Redistribution and credits

NASA lists the exact BDR, LOI and elevation collections as U.S. public domain. For each collection, a duplicate portal record omits the license and another links to U.S. government works. The records were matched on the PDS dataset ID. NASA's fallback for unmarked NASA-led mission data is CC0. The three USGS listings specify unrestricted access and ask users to cite the authors. We also checked the four original camera labels, their four PDS4 counterparts and the DEM label for a separate restriction. These records support distribution of the sampled science data and clearly credited derivatives in Galaxy Map. [BDR record](https://data.nasa.gov/dataset/messenger-mdis-map-projected-basemap-rdr-v1-0-c808b) · [LOI record](https://data.nasa.gov/dataset/mess-mdis-map-proj-low-incidence-angle-basemap-rdr-v1-0-832d6) · [DEM record](https://data.nasa.gov/dataset/messenger-mercury-mdis-level-5-dem-v1-0) · [NASA license policy](https://science.data.nasa.gov/about/license) · [Rights and label crosswalk](phase7-caloris-redistribution.json)

- **Imagery.** Applied Coherent Technology Corporation and the NASA MESSENGER team, Johns Hopkins University Applied Physics Laboratory, Arizona State University and Carnegie Institution for Science. Identify the native camera product version 2 and its tile IDs. The USGS 8-bit mosaic listings refer to their own edition 1 display products. [USGS BDR](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_global_basemap_bdr_166m) · [USGS LOI](https://astrogeology.usgs.gov/search/map/mercury_messenger_mdis_basemap_loi_global_mosaic_166m)
- **Elevation.** Kris J. Becker and colleagues, USGS Astrogeology Science Center and MESSENGER collaborators. Cite the product ID and version, the local crop, and any display or relief processing. [USGS DEM](https://astrogeology.usgs.gov/search/map/mercury_messenger_global_dem_665m)

## Review boundary

The user requested source verification first. A Blender preview requires review of this checkpoint.
