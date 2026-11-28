# Data readiness Step 7 · Scale acceptance and modeling handoff

## Benchmark and provenance

All 22 frozen limits and 11 Chrome checks passed. The accepted catalog contains 1,581,929 identities and 551 asset records. The workbench query p50/p95 were 15.40/17.39 ms across 125 loopback queries. Fresh-process and warm open p95 were 1.35 s and 37.2 ms. Peak Python workbench memory was 36.2 MiB. The catalog and index rebuilt in 43.9 s and 49.3 s with matching hashes. Staged acceptance took 10.7 s and offline fallback opened in 1.34 s. Chrome recorded zero external requests. [Complete measurements](data-readiness-step7-results.json)

The workstation baseline was measured before acceptance. It records an AMD Ryzen 7 7800X3D, 16 logical processors, 63.1 GiB usable memory, Windows 11, Python 3.13.5 and SQLite 3.49.1. The policy fixes the exact catalog, search index and calibration hashes, workloads, sample counts, and maximums. The limit values stayed frozen throughout the runs. [Workstation baseline](data-readiness-step7-workstation.json) · [Frozen policy](../catalog/data-readiness-step7-policy.json)

The full trial measures the first 30 results over loopback from a fresh process, including opening and hashing the catalog and index. Windows retains its filesystem cache. The warm trial reopens the view on the same process. Query timings include HTTP, lookup, filtering, JSON and client parsing. Memory measures the Python workbench or the separate replay runner. The startup figures are for the data workbench on this workstation.

The growth trial adds 395,483 synthetic identities and five terms per identity in a disposable copy of the search index. It replays the production queries and checks that their ordered IDs are unchanged. The import, release, and recovery tests use the original full source catalog. Synthetic identities stay outside the scientific validation and modeling ledger.

The maintenance trial rebuilds the SQLite catalog and search index from retained inputs, promotes an isolated copy and checks offline fallback with a damaged active manifest. The existing accepted workbench uses its own store. Source size in the receipt is the sum of the pinned transfer receipts. This run rebuilt offline.

## Modeling handoff

The ledger records retained identity, trajectory review and dates, physical data, located asset products, verified local payloads and modeling disposition independently. It covers Sol, all eight planets, Pluto, and all 461 moons in the pinned release. It includes coverage counts for the 15 catalog populations. Population counts can overlap. Pluto and its five moons remain visible in Phase 12 planning. The ledger also records gaps for dedicated planetary ring inventories and the inferred Oort cloud. The beyond-Earth spacecraft population is a single Mars Reconnaissance Orbiter pilot. [Body and population ledger](data-readiness-step7-ledger.json) · [NASA Oort Cloud facts](https://science.nasa.gov/solar-system/oort-cloud/facts/)

### Proposed first Phase 7 batch

1. **Mars · `solar:mars`.** Start with a planet-scale inspection of the grayscale Viking mosaic and MOLA terrain. Use an exact Mars position already covered by the Step 5 receipt. Check the NAIF body-fixed orientation and mapped landmarks for that same epoch before placing the planet. Verify bytes, projection, longitude, registration, missing pixels, elevation units and the areoid datum before creating derivatives. [USGS Viking mosaic](https://astrogeology.usgs.gov/search/map/viking_mdim2_1_grayscale_global_mosaic_232m) · [USGS MOLA elevation](https://astrogeology.usgs.gov/search/map/mars_mgs_mola_dem_463m) · [NAIF Mars-system orientations](https://naif.jpl.nasa.gov/pipermail/spice_announce/2022-December/000153.html)
2. **Phobos · `moon:mars:i`.** Include the search identity and physical dossier. Hold detailed appearance and placement pending matched-epoch orbit and body-fixed orientation checks, plus review of shape, surface sources and their terms. [JPL satellite ephemerides](https://ssd.jpl.nasa.gov/sats/ephem/)
3. **Deimos · `moon:mars:ii`.** Include its separate identity and physical dossier with the same evidence requirements. Keep its catalog record accessible during that review. [JPL satellite ephemerides](https://ssd.jpl.nasa.gov/sats/ephem/)

USGS lists the 232 m/px grayscale mosaic at about 4 GB and the 463 m/px DEM at about 2 GB. The two product records identify public-domain access and list no use constraints. Budget approximately 6 GB for transfer and 15 GB of working storage for masters, checks and derivatives. Verify the file lengths before acquisition. Both payloads are pending. The Phase 7 review starts with Mars, followed by the two moon dossiers. [USGS grayscale product](https://astrogeology.usgs.gov/search/map/viking_mdim2_1_grayscale_global_mosaic_232m) · [USGS elevation product](https://astrogeology.usgs.gov/search/map/mars_mgs_mola_dem_463m)

The initial review is bounded to one textured planet and two catalog dossiers. The remaining planets, moons, rings and other orbital populations stay in the roadmap. This checkpoint awaits approval before Phase 7 downloading, Blender work or scene placement.

## Reproduce

Run from the app repository root on the workstation. Use a new scratch directory and output path for each run. The archive and receipt paths are documented in [Step 6](data-readiness-step6.md).

```powershell
$data = '../assets-source/catalogs'
$bundle = "$data/2026-11-27-step3-release"
$index = "$data/2026-11-27-step4-review"
$science = 'docs/data-readiness-step5-results.json'
python scripts/benchmark_catalog_readiness.py run "$data/2026-11-27-step3" $bundle $index $science docs/data-readiness-step7-workstation.json .runtime/step7-replay .runtime/step7-replay.json
python scripts/catalog_readiness_ledger.py $bundle $index $science .runtime/step7-ledger.json
```
