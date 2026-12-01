# Mercury in the installed Galaxy Map desktop app

The user approved the globe and both Caloris views in the installed app. Galaxy Map 1.8.1 adds direct navigation from the globe. Open **Solar System → Mercury** and click either teal outline in Scientific mode. At the opening angle, the upper outline opens **Caloris Rim and Ailey** and the lower outline opens **Eastern Basin Interior**. Use **Back to Mercury globe** to return. The **Mercury view** selector also works by keyboard.

- **Scientific** shows MESSENGER grayscale imagery over the measured terrain. **Play orbit** runs the reviewed 24-second globe orbit or the selected eight-second regional orbit.
- **Artistic** shows neutral-gray terrain. **Play light sweep** moves the inspection light while the camera holds its review pose. The regional light tracks come from the approved Blender scenes. The globe’s sweep is illustrative.
- The teal outlines on the globe locate both Caloris regions. The installed globe uses the 4,096 × 2,048 texture and the approved 1× geometry. Both Caloris textures are 2,048 × 2,048. The map’s historical position and Mercury’s catalog and narration use its existing stable identity.

The packaged and installed 1.8.1 executables passed the offline suite. Native mouse inputs opened both regions, including the rim after rotating the globe. A drag beginning inside an outlined area still orbited. Clicks in the gap and on the far side left the globe open. Both **Back to Mercury globe** actions passed. Mercury opened in 279 ms in the installed run and the slowest of five repeat switches took 294 ms. The renderer peaked at 542 MiB working set and the GPU process at 337 MiB. The runtime released the previous view on each switch and recovered from a deliberately missing asset. The installed suite verified visible playback, reduced motion and the existing Sun, Earth, Moon, Mars, Phobos, Deimos and map workflows.

The installed archive matches the audited package, and the launch protocol points to the installed executable. The approved 1.8.0 installer is available for rollback. [Installed verification](phase7-mercury-desktop-results.json) · [Private review dashboard](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/evidence/phase7-mercury-desktop.html)

## Re-create the bundled views

From the app repository, use the verified Mercury master and its local derivatives.

```powershell
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$mercury = '../asset-projects/mercury/globe'
& $blender --background --offline-mode --disable-autoexec "$mercury/mercury-v1-review.blend" --python-exit-code 1 --python scripts/export_mercury_runtime.py -- "$mercury/derivatives-v1" assets/mercury
```

The release assets embed their own image and geometry. Scientific color and shading remain an inspection presentation. Individual crater-wall alignment retains the uncertainty measured in the source review. [Blender review](phase7-mercury-globe.md) · [Source and registration results](phase7-mercury-caloris.md)
