"""Measure playback in a visible review scene, then reset to its opening pose."""
from ctypes import Structure, WinDLL, byref, sizeof
from ctypes.wintypes import DWORD, HANDLE, BOOL
import ctypes
from hashlib import file_digest
import json
from pathlib import Path
import sys
import time

import bpy


class Memory(Structure):
    _fields_ = [("size", DWORD), ("faults", DWORD)] + [
        (name, ctypes.c_size_t) for name in
        ("peakWorking","working","peakPaged","paged","peakNonPaged","nonPaged","pagefile","peakPagefile")
    ]


def peak_memory():
    kernel = WinDLL("kernel32",use_last_error=True)
    kernel.GetCurrentProcess.restype = HANDLE
    psapi = WinDLL("psapi",use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [HANDLE,ctypes.POINTER(Memory),DWORD]
    psapi.GetProcessMemoryInfo.restype = BOOL
    result = Memory()
    result.size = sizeof(result)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),byref(result),result.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return result.peakWorking


def measure(output, launch, opening_scene="00 Mercury Globe"):
    scene = bpy.context.window.scene
    if scene.name != opening_scene:
        raise RuntimeError(f"The {opening_scene} scene must open first.")
    loaded = time.time()
    frames = set()
    scene.sync_mode = "NONE"

    def changed(active, _depsgraph):
        if active == scene:
            frames.add(active.frame_current)

    def finish():
        elapsed = time.perf_counter()-started[0]
        bpy.ops.screen.animation_cancel(restore_frame=True)
        bpy.app.handlers.frame_change_post.remove(changed)
        scene.frame_set(1)
        with Path(bpy.data.filepath).open("rb") as master:
            blend_hash = file_digest(master,"sha256").hexdigest()
        result = {"processLaunchToScriptSeconds":round(loaded-launch,2),
                  "peakWorkingSetBytes":peak_memory(),"playbackSampleSeconds":round(elapsed,2),
                  "uniqueViewportFrames":len(frames),"viewportFramesPerSecond":round(len(frames)/elapsed,2),
                  "scene":scene.name,"shading":next(a.spaces.active.shading.type for a in bpy.context.screen.areas if a.type=="VIEW_3D"),
                  "frameAfterPlayback":scene.frame_current,"offline":not bpy.app.online_access,"blendSha256":blend_hash}
        output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
        return None

    started = []
    def start():
        bpy.app.handlers.frame_change_post.append(changed)
        started.append(time.perf_counter())
        bpy.ops.screen.animation_play()
        bpy.app.timers.register(finish,first_interval=5.0)
        return None

    # Allow the packed textures and material shaders to settle before playing.
    bpy.app.timers.register(start,first_interval=7.0)


if __name__ == "__main__":
    output, timestamp, *scene = sys.argv[sys.argv.index("--")+1:]
    measure(Path(output),float(timestamp),*scene)
