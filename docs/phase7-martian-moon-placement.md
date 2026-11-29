# Mars-centered placement and illumination

At **2026-11-26 00:00 TDB** (JD 2461370.5), Mars eclipses the entire solar disk from every point on Phobos. Deimos has an unobstructed view of the Sun on its sunward side. These are fixed-epoch geometric calculations. The historical scene includes direct sunlight only. The illustrative sweep lets the reviewer inspect both moons’ surfaces.

| Quantity | Phobos | Deimos |
| --- | ---: | ---: |
| Distance from Mars’s center | 9,397.816 km | 23,462.812 km |
| Distance in equatorial Mars radii | 2.767 | 6.909 |
| Angular separation of Sun and Mars centers from the moon’s center | 17.186° | 164.264° |
| Maximum solar angular radius over the moon | 0.165° | 0.165° |
| Minimum margin over the entire model | 3.587° inside the Mars limb | 155.753° clear of the Mars limb |

The verifier reads the original JPL Horizons samples for each moon’s Mars-relative position and direction to the Sun. It independently places them in the Mars body frame and checks the result against the earlier body-frame and center receipts. The NAIF PCK supplies Mars’s equatorial and polar radii (3,396.19 and 3,376.20 km) and the solar radius (695,700 km). The outermost OBJ vertex sets each moon’s enclosing radius. The calculation bounds how much the two apparent directions and angular radii could vary over that sphere. This covers the solar limb and both near and far sides of each model. The result describes geometric direct illumination at this instant. Local terrain, Mars’s atmosphere and light reflected from Mars are outside the calculation. [JPL Horizons](https://ssd.jpl.nasa.gov/horizons/manual.html) · [NAIF PCK00011](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/pck00011.tpc) · [Placement receipt](phase7-martian-moon-placement.json)

## Surface checks

The local Viking and SBMT comparison shows Stickney’s rim, a smaller crater inside the basin, and adjacent grooves in consistent orientation. On Deimos, a cluster of craters near the prime meridian recurs in the Thomas high-pass Viking mosaic and the shaded model. The PDS display label describes how to display its FITS rows, without identifying geographic north. Comparing four possible row and column orientations against the independently projected XYZ mesh favored the native array order. Across a 66° by 41° window, the best edge correlation was 0.434 for native order, 0.205 for reversed columns, 0.064 for reversed rows and 0.065 for reversing both. The best local offset was 0.5° in longitude and 3.5° in latitude. The comparison image retains nominal coordinates so the offset remains visible. [Viking Phobos mosaic, Phil Stooke / USGS](https://astrogeology.usgs.gov/search/map/phobos_viking_global_mosaic_5m) · [Thomas archive](https://doi.org/10.26033/g5e0-kh52) · [SBMT shapes](https://sbmt.jhuapl.edu/shared-files/)

NASA’s labeled Mars Global Surveyor reference identifies Swift and Voltaire. The Gazetteer gives planetographic west-positive coordinates with unknown control networks for these two craters. The image and shape comparison supports the terrain’s regional orientation. Precise labels attached to individual mesh facets require registration to the named reference features. [NASA labeled image](https://science.nasa.gov/photojournal/pj-deimos/) · [Swift](https://planetarynames.wr.usgs.gov/Feature/5789) · [Voltaire](https://planetarynames.wr.usgs.gov/Feature/6431)

An additional comparison sampled one radial intercept in each of 288 approximately equal-area sectors on each moon. Against older Willner and Thomas NAIF shapes, the unregistered median absolute radial differences were 235 m on Phobos and 419 m on Deimos. The 95th percentiles were 503 m and 1,677 m. These compare different releases in their native coordinates. The published shape comparison fitted a rigid transformation to align the models before estimating their differences. Neither the raw radial differences nor the angular eclipse margins are positional uncertainty estimates. [Ernst et al.](https://doi.org/10.1186/s40623-023-01814-7)

## Reproduce the local views

Run from the Galaxy Map repository with the retained source cache. The PNGs stay beside the local Blender review projects.

```powershell
$env:PYTHONPATH = @((Resolve-Path '../assets-source/catalogs/step5-dependencies').Path, (Resolve-Path '../assets-source/mars/deps').Path) -join ';'
python scripts/check_martian_moon_placement.py ../assets-source/mars ../assets-source/martian-moons .runtime/martian-moon-placement.json
python scripts/draw_martian_moon_placement.py .runtime/martian-moon-placement.json ../asset-projects/martian-moons/mars-placement.png
python scripts/render_martian_moon_landmarks.py ../assets-source/martian-moons ../asset-projects/martian-moons/landmarks.png
```
