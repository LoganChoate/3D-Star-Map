# Phase 7 · Phobos and Deimos source review

The source and placement review uses the same epoch as the approved Mars close-up, JD 2461370.5 TDB (November 26, 2026 at 00:00 TDB). Phobos and Deimos have independent catalog identities and a reproducible position and orientation at that instant.

| Body | Catalog identity | Distance from Mars’s center | Body-fixed reference |
| --- | --- | ---: | --- |
| Phobos | `moon:mars:i` | 9,397.816 km | `IAU_PHOBOS` |
| Deimos | `moon:mars:ii` | 23,462.812 km | `IAU_DEIMOS` |

Eight Horizons requests supplied the Sun vector from each center and from three synthetic sites one kilometer along the body axes. Subtracting the site and center vectors gives the modeled directions of the axes. The local NAIF PCK00011 evaluation agreed within 0.11 mm across the six synthetic sites. Direct versus composed center samples also closed within 0.060 mm. These residuals quantify agreement between the numerical models at this date. Physical orbit and orientation uncertainties are much larger. The receipt retains Mars-centered coordinates and velocity, the position in `IAU_MARS`, the moon rotation matrices, and the direction of the Sun in each body frame. [Horizons manual](https://ssd.jpl.nasa.gov/horizons/manual.html) · [NAIF PCK00011](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/pck00011.tpc)

## Preview sources

- **Phobos.** Use the matched SBMT Ernst et al. 73 m v004 shape and facet albedo for a first preview. The release listing documents the shift to remove the center-of-mass versus center-of-figure offset and the migration to PCK00011. Use the full 14,400 × 7,200 USGS Viking mosaic as a separate visual reference for Stickney and the groove networks. Illumination varies across the mosaic, and the archive describes appearance edits where images meet. Its product record lists public-domain access and asks for author citation. [SBMT release](https://sbmt.jhuapl.edu/shared-files/) · [USGS mosaic](https://astrogeology.usgs.gov/search/map/phobos_viking_global_mosaic_5m) · [Stickney](https://planetarynames.wr.usgs.gov/Feature/5707)
- **Deimos.** Use the matched SBMT Ernst et al. 83 m v002 shape and facet albedo. Its release listing documents a shift to remove the center-of-mass versus center-of-figure offset. The published model comparison estimates up to about 2 m of Deimos surface-feature displacement from the old and newer PCK pole and meridian solutions. Verify landmark orientation in the preview, including Swift and Voltaire. The downloaded Thomas PDS archive also contains a 1,440 × 720 high-pass Viking mosaic. Its label specifies black pixels where coverage is poor or absent. Use HiRISE and Hera images to cross-check appearance and coverage. HiRISE’s reference is enhanced color, and the referenced Hera clip uses color enhancement. [Ernst et al.](https://doi.org/10.1186/s40623-023-01814-7) · [Thomas PDS archive](https://doi.org/10.26033/g5e0-kh52) · [NASA HiRISE image](https://science.nasa.gov/photojournal/martian-moon-deimos-in-high-resolution/) · [ESA Hera sequence](https://www.esa.int/media/hera-s-mars-flyby-asteroid-framing-camera-colourised)
- **Fallback geometry.** The retained Willner Phobos kernel carries 274,874 triangles in `IAU_PHOBOS`. The Thomas Deimos kernel carries 5,184 triangles in `IAU_DEIMOS`. The Deimos kernel is an archived former release. Keep it as a coarse silhouette cross-check. NAIF publishes terms for redistribution of kernels it distributes. Confirm applicable credit and reuse terms for any derived assets. [NAIF Phobos files](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/dsk/satellites/) · [NAIF Rosetta files](https://naif.jpl.nasa.gov/pub/naif/ROSETTA/kernels/dsk/former_versions/) · [NAIF use and distribution rules](https://naif.jpl.nasa.gov/naif/rules.html)

| Verified SBMT input | Triangles | Facets with a reported albedo value | Surface area with a reported value |
| --- | ---: | ---: | ---: |
| Phobos 73 m v004 | 786,432 | 786,432 | 100% |
| Deimos 83 m v002 | 196,608 | 124,012 | 62.5% |

Both meshes are closed and outward-facing. Every coloring row’s centroid matched its geometric facet to machine precision. The reported coverage counts finite, non-negative values in the released table. It measures the availability of an albedo value and does not establish independent image coverage or uniform confidence.

The SBMT files are publicly downloadable. The paper has an article license. The SBMT download listing and the retained product labels leave redistribution terms for the exact OBJ and coloring CSV files unspecified. Keep those files local for the review and confirm the terms for distributed derivatives before bundling them in Galaxy Map. The full-resolution SBMT releases, 18 m for Phobos and 20 m for Deimos, remain indexed. The smaller inputs support the first preview and let us measure how much more detail a larger release would add. [SBMT release](https://sbmt.jhuapl.edu/shared-files/) · [Ernst et al.](https://doi.org/10.1186/s40623-023-01814-7)

## Next review

Build one Blender proof per moon. Start with the checked historical Sun direction and a grayscale surface. Display areas with missing albedo using a documented neutral fill. Compare silhouettes and features against source imagery and show an illustrative survey light sweep. Use a dated Mars-centered placement view to check scale and parent-relative position. Review both proofs before including the moons in the desktop experience or proceeding to the next planet.

## Offline replay

Raw source files and transfer receipts are under `assets-source/martian-moons`. Run these commands from the app repository root with the already retained Python packages.

```powershell
$env:PYTHONPATH = @((Resolve-Path '../assets-source/catalogs/step5-dependencies').Path, (Resolve-Path '../assets-source/mars/deps').Path) -join ';'
python scripts/validate_martian_moons.py replay ../assets-source/martian-moons/horizons ../assets-source/mars .runtime/martian-moon-geometry.json
python scripts/validate_martian_moon_sources.py ../assets-source/martian-moons .runtime/martian-moon-sources.json
```

[Frame and position receipt](phase7-martian-moon-geometry.json) · [Source verification receipt](phase7-martian-moon-sources.json)
