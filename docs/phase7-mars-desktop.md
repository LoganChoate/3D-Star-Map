# Phase 7 · Mars in the desktop app

The user approved the Blender preview. Galaxy Map 1.6.0 is installed on the Windows workstation. In the desktop app, choose **Solar System → Mars** to open the terrain, catalog record and optional narration.

- **Scientific** opens on the reviewed camera pose. Play the eight-second turntable to orbit under the fixed historical Sun direction at JD 2461370.5 TDB.
- **Artistic** opens on the reviewed survey pose. Play the eight-second light sweep while the camera holds that pose.
- Playback starts paused in both modes. Drag to orbit, scroll to zoom, or choose **Reset view** to return to the review pose and light.

The close-up carries the reviewed MOLA mesh at 1× relief and a 4,096 × 2,048 grayscale texture averaged in linear light from the Viking 8K authoring derivative. The self-contained GLB is 13,299,416 bytes with 261,120 triangles. The app uses orthographic framing and real-time WebGL shading. The separate Solar System overview retains its catalog positions and historical epoch. Phobos and Deimos remain in their dated source dossiers pending their body-fixed placement and visual review.

The actual installed executable passed local asset integrity, native Mars selection, playback and visible pixel changes in both modes, catalog and narration identity, failed-load recovery, graphics resource release, and regression checks for the Sun, Moon, Earth and map. The test blocked application-session networking. It recorded zero unintended remote requests and canceled both deliberate probes. The installed archive matches the packaged source, and the launch protocol points to the installed executable. The verified 1.5.0 installer is retained for rollback.

[Installed verification receipt](phase7-mars-desktop-results.json) · [Blender proof and approval](phase7-mars-review.md) · [Phase 7 dashboard](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/#phase-7)

## Export from the approved project

Run from the app repository root on the workstation. The export verifies the saved Blender file and source texture against the original review receipt.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
& $blender --background --disable-autoexec '../asset-projects/mars/mars-v1-review.blend' --python-exit-code 1 --python scripts/export_mars_runtime.py -- --viking '../asset-projects/mars/derivatives-v1/viking-8192.png' --motion '../evidence/phase7/mars-pilot/motion/mars-motion-review.json' --mean-radius-km 3389.5 --output 'assets/mars'
```
