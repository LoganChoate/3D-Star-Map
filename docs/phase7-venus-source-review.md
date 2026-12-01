# Venus source review

**The verified sources support a Venus globe with two views.** A dated Akatsuki ultraviolet view can show measured cloud structure in its observed area. A separate Magellan view can show radar brightness and broad measured relief. The June 2016 cloud observation and the two Magellan globe rasters are the recommended inputs for the first review.

[![Side-by-side Venus radar, elevation and cloud measurements](phase7-venus-source-comparison.png)](phase7-venus-source-comparison.png)

## Coverage

| Source | Exact product | Measured footprint |
| --- | --- | ---: |
| Radar | USGS Magellan C3-MIDR global mosaic, 2.025 km per pixel, 18,775 × 9,388 | 97.14% of Venus by area |
| Elevation | USGS Magellan GTDR V02, original with gaps, 4.641 km per pixel, 8,192 × 4,096 | 97.39% |
| Shared surface coverage | Radar validity sampled at every GTDR pixel center | 95.14% |
| Recommended cloud frame | Akatsuki UVI 365 nm L3b v21, 2016-06-16 09:17:29 UTC | 49.15% mapped footprint, 28.17% after screening |

The two complete Magellan TIFFs passed the USGS object checksum. Coverage uses latitude-weighted cell areas and the source NoData values, zero for the radar mosaic and −32,768 for GTDR. Valid elevation values range from **−2,951 to +11,687 m**. The detached GTDR label points to the original version with gaps. Its gap-filled sibling is a separate product. The 75 m left-looking FMAP is a future regional source. Its catalog reports approximately 92% coverage and a 109 GB file. This checkpoint verified its archived label and reuse terms. [USGS C3-MIDR](https://astrogeology.usgs.gov/search/map/venus_magellan_global_c3_mdir_mosaic_2025m) · [USGS GTDR V02](https://astrogeology.usgs.gov/search/map/venus_magellan_global_topography_4641m) · [USGS native FMAP](https://astrogeology.usgs.gov/search/map/venus_magellan_sar_fmap_left_look_global_mosaic_75m)

## Alignment

The radar and elevation GeoTIFFs use north-up, east-positive, planetocentric coordinates on a **6,051 km** mapping sphere. For each raster the GeoTIFF and detached PDS3 label agree on the origin after the pixel-center convention is applied. The grids have different spacing, so compare them by longitude and latitude.

At **Mead**, the measured median rim band stands about **568 m** above the interior in the elevation grid. Radar shows the crater in the same area, with a brighter rim band than the exterior. **Isabella** shows a **711 m** median rim-to-interior difference, with its radar rim also brighter than the exterior. The corresponding radar probes shifted 180° had little or reversed rim contrast. **Klenova** has radar coverage at its cataloged location, while only about **42%** of the sampled elevation rim band is valid. These checks support broad geographic placement. Individual crater-wall offsets and independent absolute accuracy remain unmeasured. [IAU Mead](https://planetarynames.wr.usgs.gov/Feature/3787) · [IAU Isabella](https://planetarynames.wr.usgs.gov/Feature/2723) · [IAU Klenova](https://planetarynames.wr.usgs.gov/Feature/3063)

The Akatsuki files store **east-positive 0–360°** longitude with latitude increasing south to north. A north-up −180–180° export needs a longitude roll and a latitude flip. The archive uses a 70 km assumed cloud-top altitude. Keep those measurements on an atmospheric shell. At each timestamp the companion file uses the same observation and successful limb fit. The June frame’s independently calculated solar incidence agreed within **0.010° at the 95th percentile**. The companion values bracketed **97.29% of 20,000** sampled radiances with the index interpretation tested in the receipt. This establishes placement consistency for the mapped frame. It leaves the absolute horizontal accuracy of the clouds unmeasured. [JAXA product and coordinate method](https://darts.isas.jaxa.jp/missions/akatsuki/doc/l3/vco_l3_algorithm_v01.pdf)

| Akatsuki 365 nm observation (UTC) | Screened area | Companion radiance bracket | Review |
| --- | ---: | ---: | --- |
| 2016-06-16 09:17:29 | 28.17% | 97.29% | Recommended for first review |
| 2016-10-31 15:32:15 | 7.39% | 100.00% | Passing crescent |
| 2016-10-31 17:32:16 | 7.55% | 100.00% | Passing crescent |
| 2019-07-04 17:04:49 | 27.52% | 77.06% | Held for further investigation |

The review screen requires finite positive radiance, solar incidence ≤85° and emission ≤70°. The three passing frames cover **35.72%** of Venus in union across different observation times. That coverage is useful for choosing viewpoints. Each scientific cloud image retains its own timestamp and coverage mask. The 2019 observation is held because its radiances did not consistently agree with its companion interpolation samples. [JAXA UVI maps and usage](https://darts.isas.jaxa.jp/doi/vco/vco-00016.html)

## Redistribution

- **Akatsuki.** The exact longitude–latitude map dataset v1.1 lists **CC BY 4.0**. Credit Murakami, Ogohara, Takagi, Kashimura, Yamada, Kouyama, Horinouchi and Imamura (2025), ISAS/JAXA DARTS, DOI 10.17597/isas.darts/vco-00016. Link the license and identify the coordinate conversion, contrast treatment, screening and false color when used. Carry the observation IDs into distributed derivatives. [Dataset citation and terms](https://darts.isas.jaxa.jp/doi/vco/vco-00016.html) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **Magellan.** USGS lists the selected C3-MIDR radar and GTDR elevation products, and the optional FMAP, as public domain. GTDR explicitly asks users to cite the authors. NASA’s dataset IDs link to U.S. public-domain terms. Carry Magellan Team and USGS Astrogeology credits in both views. The GTDR product lists Peter Ford, Gordon Pettengill, Fang Liu and Joan Quigley as originators. [NASA C3-MIDR](https://data.nasa.gov/dataset/mgn-v-radar-system-derived-midr-compressed-thrice-v1-0) · [NASA GTDR](https://data.nasa.gov/dataset/mgn-v-rdrs-5-global-data-record-topographic-v1-0) · [NASA FMAP](https://data.nasa.gov/dataset/mgn-v-rdrs-derived-digital-image-map-data-record-v1-0)

## Review decision

Use the dated June 2016 cloud frame with its measured footprint marked. For the terrain view, use the C3-MIDR radar mosaic, GTDR at 1× relief, and an explicit gap mask. Radar grayscale describes backscatter. It needs a label when displayed as a surface texture. Mead is the strongest first regional comparison. [Numeric results and source hashes](phase7-venus-source-results.json)

The source checkpoint is ready for review before Blender authoring.
