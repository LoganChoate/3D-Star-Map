# Venus in Galaxy Map

This is the historical 1.9.0 workstation review. The current release packages Venera 13 and retains Venera 14 as a landmark and archive reference. [Offline release parity](phase7-release-parity.md)

Open **Solar System → Venus** and use the **Venus view** selector. Both globes support drag to orbit, scroll to zoom, and **Play turntable** for a 24-second inspection turn. With the globe focused, Space plays or pauses and Home resets the view. The two lander views have a **Back to Magellan Surface** button.

- **Magellan Surface** bundles the reviewed 1× terrain mesh and a 4,096 × 2,048 radar texture. Radar and elevation both cover about 95.1% of Venus. Rust marks missing radar, blue marks missing elevation, violet marks both missing, and amber rings locate the landers.
- **Akatsuki Clouds** shows the June 16, 2016, 09:17 UTC 365 nm ultraviolet observation in false color on its nominal 70 km shell. The globe retains 28.2% usable coverage after screening. Slate hatching marks other areas.
- **Venera 13 and 14** show the reviewed ground-level scans with approximate site locators. The verified scans are provisioned separately in the local image library. A workstation without them still shows the locator and NASA archive link.

Venus retains its existing catalog identity and historical map position. The catalog's volumetric radius is 6,051.8 km. Magellan geometry retains the source mapping datum of 6,051 km.

Galaxy Map 1.9.0 passed the packaged and installed Windows checks with application networking disabled. The installed run opened Magellan in 267 ms and Akatsuki in 56 ms. Both turntables changed the rendered view, and repeated visits released the previous view’s geometry, textures, or image URL. Both local Venera scans decoded, and the app recorded zero unintended network requests. The launch protocol still points to the installed executable. [Installed verification](phase7-venus-desktop-results.json) · [Private dashboard](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/evidence/phase7-venus-desktop.html)

## Reproduce the 1.9.0 review assets

The commands below refer to the source at the [1.9.0 checkpoint](https://github.com/LoganChoate/3D-Star-Map/pull/41).

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$blend = '../asset-projects/venus/venus-v1-review.blend'
$local = '../evidence/phase7/venus-desktop/local-library'
& $blender -b $blend --offline-mode --disable-autoexec --python-exit-code 1 -P scripts/export_venus_runtime.py -- docs/phase7-venus-blender-results.json assets/venus $local
./scripts/provision_venus_panoramas.ps1 -SourceDirectory $local
```

The installer includes both GLB globes, the two locator renders, and source records. The Venera scans remain in the local library because NASA's archive identifies third-party imagery whose redistribution status is unclear. [Venera 13](https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/v13_vg261_262.html) · [Venera 14](https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/v14_yg06848.html) · [Blender review and observation credits](phase7-venus-blender.md)
