# Phase 7 · Mars Blender review

The Mars proof is ready for visual review. The full Viking grayscale and MOLA elevation masters are verified and retained under `assets-source/mars`. The packed review project is `asset-projects/mars/mars-v1-review.blend`. Its surface uses the 8,192 × 4,096 Viking derivative and MOLA elevations registered to the PDS areoid. The Blender mesh retains 130,562 vertices and a closed surface.

## Review in Blender

- **Historical sunlight and turntable.** The camera travels around Mars while sunlight stays fixed to the retained historical direction at JD 2461370.5 TDB. The model keeps that epoch throughout the turntable.
- **Illustrative survey light.** The camera stays fixed while the light moves across the terrain. Compare how the sweep reveals the rims and broad changes in elevation.

The clips are both eight seconds at 30 frames per second. The saved project contains its Viking texture. The authoring audit checked the evaluated camera and light at four frames in each scene, matched the packed texture to its source derivative, and decoded every video frame. It compared and preserved the saved Blender project hash. The grayscale surface and lighting views are ready for review before desktop scene placement. The Phobos and Deimos dossiers retain the dated position samples from the source checkpoint.

The live review window was opened at frame 1 in the Rendered camera view. Use the scene selector to switch views, and press Space while the pointer is over the viewport to play or pause. If Blender opens the file in Solid view on a later launch, choose the rightmost viewport shading sphere to restore the lighting and texture.

[Mars review and motion previews](https://galaxy-map-execution.loganvchoategmail-com.chatgpt.site/evidence/phase7-mars-review.html) · [Review receipt](phase7-mars-review-results.json) · [Source and frame checkpoint](phase7-mars-source-checkpoint.md)

## Reproduce the motion review

Run from the app repository root on the workstation.

```powershell
$review = '../evidence/phase7/mars-pilot'
$blender = 'C:/Program Files/Blender Foundation/Blender 4.4/blender.exe'
$ffmpeg = (Get-Command ffmpeg.exe).Source
$ffprobe = (Get-Command ffprobe.exe).Source
& $blender --background --disable-autoexec '../asset-projects/mars/mars-v1-review.blend' --python-exit-code 1 --python scripts/render_mars_review_media.py -- "$review/mars-blender-review.json" '../asset-projects/mars/derivatives-v1/manifest.json' "$review/motion" $ffmpeg $ffprobe
```
