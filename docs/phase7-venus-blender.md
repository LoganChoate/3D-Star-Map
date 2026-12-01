# Venus Blender review

Open `asset-projects/venus/venus-v1-review.blend` from the Galaxy Map Project folder.
Use the upper-right scene selector. With the pointer over either globe, press Space to play or pause the 24-second turntable.

| Scene | What it shows |
| --- | --- |
| 00 Venus · Magellan Surface | Full globe with grayscale radar backscatter and 1× elevation on the 6,051 km datum. Rust marks missing radar, blue marks missing elevation, and purple marks both missing. Amber circles locate the Venera landing sites. |
| 01 Venus · Akatsuki Clouds | Full globe on a nominal 70 km cloud shell. Violet shows contrast-stretched 365 nm ultraviolet radiance from June 16, 2016. Slate hatching marks screened-out or unobserved areas. The turntable presents a fixed observation. |
| 02 Venera 13 · Landing Site | Archived color scan from March 1, 1982, with the approximate site indicated on the radar locator. |
| 03 Venera 14 · Landing Site | Two archived black-and-white panoramas from March 5, 1982, with an approximate radar locator. |

The Magellan datasets share about 95.1% coverage by area. Preview heights average nearby valid elevation cells.
Where the contributing cells are all missing, the mesh retains the reference sphere and the rendered coverage mask remains visible.
The Akatsuki view retains the 28.2% usable footprint from the June frame. The motion is an inspection turntable.

The landing-site views show the actual camera scans on image planes. The locator is approximate and the panoramas
retain their original scan framing. The known camera images cover the foreground and are treated as archival
photos. The NASA archive identifies the images as third-party material and does not confirm public-domain status.
The scans are packed for local review. The dashboard and repository link the NASA copies.
[Venera 13 scan](https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/v13_vg261_262.html) ·
[Venera 14 scans](https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/v14_yg06848.html)

The globe materials use the two verified NASA/USGS Magellan products. The cloud layer uses Murakami et al. (2025),
ISAS/JAXA DARTS, DOI 10.17597/isas.darts/vco-00016, CC BY 4.0. Changes include longitude and latitude reordering,
coverage screening, contrast stretch, and false color. [Full source verification](phase7-venus-source-review.md) ·
[JAXA product](https://darts.isas.jaxa.jp/doi/vco/vco-00016.html) ·
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

The [verification record](phase7-venus-blender-results.json) captures the input archive and packed-image hashes,
mesh checks, height samples, offline renders and live opening sample. User review is the next checkpoint.
