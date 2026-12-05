"""Check PE's native timeline in a running test instance; uses PMX_MCP_PORT."""
import argparse
import json
from pathlib import Path
import time

import mcp_client as pmx


def call(name, **args):
    text, result = pmx.call(name, args)
    if result.get("isError"):
        raise RuntimeError(f"{name}: {text}")
    return json.loads(text)


def expect_error(name, **args):
    text, result = pmx.call(name, args)
    if not result.get("isError"):
        raise RuntimeError(f"{name} unexpectedly accepted {args}: {text}")


def verify(model, motion):
    pmx.start()
    if model:
        call("open_model", path=str(model))
        call("preview_load_vmd", path=str(motion))
    call("preview_stop")
    baseline = call("preview_get_frame")
    lo, hi = baseline["min_frame"], baseline["max_frame"]
    if hi - lo < 12:
        raise RuntimeError("This smoke test requires a motion of at least 12 frames.")
    if baseline["playing"] or not baseline["seek_enabled"]:
        raise RuntimeError(f"PE did not report a stopped, seekable timeline: {baseline}")

    targets = [lo + (hi-lo)*2//3, lo + (hi-lo)//4, hi, lo]
    for expected in targets:
        written = call("preview_seek_frame", frame=expected)
        observed = call("preview_get_frame")
        if any(r["current_frame"] != expected or r["playing"] for r in (written, observed)):
            raise RuntimeError(f"Native cursor mismatch on seek to {expected}: {written}, {observed}")

    for invalid in [lo-1, hi+1, 1.5, str(lo), True, None]:
        expect_error("preview_seek_frame", frame=invalid)
    expect_error("preview_seek_frame")
    if call("preview_get_frame")["current_frame"] != lo:
        raise RuntimeError("An invalid seek moved the native frame cursor.")

    frames = []
    try:
        call("preview_play")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = call("preview_get_frame")
            if state["playing"]:
                if state["seek_enabled"]:
                    raise RuntimeError(f"PE reported seek enabled while playing: {state}")
                frames.append(state["current_frame"])
                if len(set(frames)) >= 3:
                    expect_error("preview_seek_frame", frame=lo)
                    break
            time.sleep(.04)
        if len(set(frames)) < 3:
            raise RuntimeError(f"Native playback did not report three distinct frames: {frames}")
    finally:
        call("preview_stop")
    first = call("preview_get_frame")
    time.sleep(.2)
    second = call("preview_get_frame")
    if first["playing"] or second["playing"] or first["current_frame"] != second["current_frame"]:
        raise RuntimeError(f"Native timeline did not stay stopped: {first}, {second}")
    print(json.dumps({"range": [lo, hi], "seek": targets, "playing_frames": frames,
                      "stopped": second["current_frame"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", nargs="?", type=Path, help="PMX to load in the isolated test host")
    parser.add_argument("motion", nargs="?", type=Path, help="VMD to load; omit both paths to use the open preview")
    args = parser.parse_args()
    if bool(args.model) != bool(args.motion):
        parser.error("Supply both paths or omit both.")
    if args.model and (not args.model.is_file() or not args.motion.is_file()):
        parser.error("The model and motion must exist.")
    try:
        verify(args.model.resolve() if args.model else None, args.motion.resolve() if args.motion else None)
    except (ValueError, RuntimeError, pmx.NotRunning) as error:
        parser.exit(1, f"{error}\n")
