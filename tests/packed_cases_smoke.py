"""Compare a packed Fix with independent PE bakes in a dedicated test instance."""
import argparse
import json
from pathlib import Path
import sys
import time

from native_fix_smoke import read_tracks

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pe_bake import bake, call, mcp


FIXTURES = Path(__file__).resolve().parent / "fixtures"
CASES = {
    "基线 A": None,
    "末端质量": {"bodies": [{"index": 2, "mass": 0.2, "rotation_damping": 0.35}]},
    "关节限位": {"joints": [{"index": 0, "angle_low": [0, 0, 0], "angle_high": [0, 0, 0]}]},
    "重复基线": None,
}


def run(model, motion, folder):
    folder.mkdir(parents=True, exist_ok=False)
    controls = {}
    for i, (name, patch) in enumerate(CASES.items()):
        if i == 3:
            controls[name] = controls["基线 A"]
            continue
        path = folder / f"control-{i}.vmd"
        bake(model, motion, path, patch)
        controls[name] = read_tracks(path)

    # Keep an unrelated model with an unsaved change in the editor while using the tool.
    editor_model = FIXTURES / "two-link.pmx"
    call("open_model", path=str(editor_model))
    call("set_model_info", comment="Unsaved packed validation marker")
    before = call("get_model_info")
    inputs = {"model": str(model), "motion": str(motion), "path": str(folder / "packed.vmd"),
              "cases": [{"name": name, "parameters": patch} for name, patch in CASES.items()]}
    try:
        invalid_output = folder / "rejected.vmd"
        invalid = dict(inputs, path=str(invalid_output), cases=[
            inputs["cases"][0], {"name": "bad", "parameters": {"joints": [{"index": 999999, "mass": 5}]}}])
        error, result = mcp.call("preview_bake_cases", invalid)
        if not result.get("isError") or invalid_output.exists():
            raise AssertionError(f"Invalid case was accepted: {error}")

        job = call("preview_bake_cases", **inputs)
        tracks = job["tracks"]
        if set(tracks) != CASES.keys():
            raise AssertionError(f"Unexpected case names: {tracks}")
        aliases = [alias for mapping in tracks.values() for alias in mapping.values()]
        if not aliases or len(aliases) != len(set(aliases)):
            raise AssertionError(f"Missing or overlapping case tracks: {tracks}")
        until = time.monotonic() + 120
        while job["status"] not in ("completed", "failed") and time.monotonic() < until:
            job = call("preview_export_fix", job_id=job["job_id"], wait_ms=500)
        if job["status"] != "completed":
            raise RuntimeError(job)
        if call("get_model_info") != before:
            raise AssertionError("Using the packed preview changed the model in the main editor.")
        output = read_tracks(Path(inputs["path"]))
        counts = {}
        for case, reference in controls.items():
            mapping = tracks[case]
            expected = {mapping.get(bone, bone): frames for bone, frames in reference.items()}
            observed = {name: rows for name, rows in output.items() if name not in aliases or name in mapping.values()}
            if expected != observed:
                raise AssertionError(f"{case}: stored per-frame transforms differ from the independent Fix")
            counts[case] = sum(len(frames) for bone, frames in reference.items() if bone in mapping)
            if counts[case] == 0:
                raise AssertionError(f"{case}: no mapped physics keys were compared")
        if controls["基线 A"] == controls["关节限位"]:
            raise AssertionError("The reference motion did not reveal the change in Joint limits.")
        summary = {"cases": len(tracks), "job_id": job["job_id"], "bone_keys": job["bone_key_count"],
                   "compared_physics_keys": counts, "tracks": tracks}
        (folder / "checked.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Native Fix matches the independent runs:", counts)
    finally:
        call("open_model", path=str(editor_model))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the evidence")
    parser.add_argument("--model", type=Path, default=FIXTURES / "three-link.pmx")
    parser.add_argument("--motion", type=Path, default=FIXTURES / "three-link-drive.vmd")
    args = parser.parse_args()
    run(args.model.resolve(), args.motion.resolve(), args.output.resolve())
