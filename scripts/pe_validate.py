"""Bake compatible PMX physics parameter cases in one native PE Fix."""
import argparse
import json
import math
from pathlib import Path
import sys
import time

if __package__:
    from .pe_bake_batch import unique_fields
else:
    from pe_bake_batch import unique_fields


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from mcp_client import Client, wait_for_fix


def case_rows(cases):
    if not isinstance(cases, dict):
        cases = json.loads(Path(cases).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
    if not isinstance(cases, dict) or not cases:
        raise ValueError("Expected a nonempty JSON object {case_name: parameters_or_null}.")
    rows = []
    for name, patch in cases.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each case needs a nonempty name.")
        if patch is not None:
            if not isinstance(patch, dict) or not patch or patch.keys() - {"bodies", "joints"}:
                raise ValueError(f"{name}: supply bodies/joints edits, or null to use the original model.")
            if not any(patch.values()):
                raise ValueError(f"{name}: supply at least one edit, or null for a baseline.")
            for group, edits in patch.items():
                if not isinstance(edits, list):
                    raise ValueError(f"{name}.{group} must be an array.")
                seen = set()
                for edit in edits:
                    if not isinstance(edit, dict) or type(edit.get("index")) is not int or len(edit) < 2:
                        raise ValueError(f"{name}.{group}: each entry needs an integer index and an edit.")
                    index = edit["index"]
                    if index < 0 or index in seen:
                        raise ValueError(f"{name}.{group}: duplicate or negative index {index}.")
                    seen.add(index)
        rows.append({"name": name, "parameters": patch})
    json.dumps(rows, allow_nan=False)
    return rows


def write_report(folder, report):
    temp = folder / "report.json.tmp"
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(folder / "report.json")


def check_tracks(client, output, report, cases):
    mapping = report.get("tracks")
    if not isinstance(mapping, dict) or set(mapping) != {row["name"] for row in cases}:
        raise ValueError("Packed job returned an incomplete case-to-bone map.")
    mapped = set()
    for name, bones in mapping.items():
        if not isinstance(bones, dict) or not bones:
            raise ValueError(f"No simulated bones mapped for {name}.")
        for bone, label in bones.items():
            if not isinstance(bone, str) or not isinstance(label, str) or not label or label in mapped:
                raise ValueError(f"Missing or ambiguous baked track for {name} / {bone}.")
            mapped.add(label)
    stats = {}
    cursor = 0
    while cursor is not None:
        page = client.call_json("list_vmd_bone_tracks", path=str(output), cursor=cursor, limit=2048)
        for row in page["tracks"]:
            if row["bone"] in mapped:
                stats[row["bone"]] = row
        cursor = page["next_cursor"]
    # Passive descendants can follow a parent transform without an explicit VMD key.
    # The native exporter verifies all body-driven tracks before publishing the VMD.
    for label in sorted(mapped - stats.keys()):
        stats[label] = {"bone": label, "key_count": 0, "first_frame": None, "last_frame": None}
    report["track_stats"] = stats


def validate_cases(model, motion, cases, output_dir, *, port=None, timeout=300):
    """Return a report including tracks[case_name][source_bone] and the packed VMD path.

    model and motion are paths. cases can be a name-to-patch dict or its JSON path.
    output_dir must be new. timeout limits the wait for an accepted native Fix job.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be finite and positive.")
    model, motion = Path(model).resolve(), Path(motion).resolve()
    for path, suffix in ((model, ".pmx"), (motion, ".vmd")):
        if path.suffix.lower() != suffix or not path.is_file():
            raise ValueError(f"Expected an existing {suffix}: {path}")
    rows = case_rows(cases)
    client = Client(port)
    folder = Path(output_dir).resolve()
    if folder.exists():
        raise FileExistsError(f"Supply a new output directory: {folder}")
    folder.mkdir(parents=True, exist_ok=False)
    output = folder / "packed.vmd"
    report = {"model": str(model), "motion": str(motion), "path": str(output), "port": client.port,
              "case_count": len(rows), "parameters": {row["name"]: row["parameters"] for row in rows}}
    started = time.perf_counter()
    try:
        client.start()
        job = client.call_json("preview_bake_cases", model=str(model), motion=str(motion),
                               path=str(output), cases=rows)
        report.update(job, native_fix_count=1)
        write_report(folder, report)
        done = wait_for_fix(job, client.call_json, timeout)
        report.update(done)
        if report["bytes"] != output.stat().st_size:
            raise ValueError("Packed VMD size differs from the job result.")
        check_tracks(client, output, report, rows)
    except Exception as error:
        report["last_known_job_status"] = report.get("status")
        report.update(status="client_error", message=str(error))
        raise
    finally:
        report["elapsed_s"] = time.perf_counter() - started
        client.close()
        write_report(folder, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("motion", type=Path)
    parser.add_argument("cases", type=Path, help="JSON map of case names to parameter patches or null")
    parser.add_argument("output_dir", type=Path, help="New directory for packed.vmd and report.json")
    parser.add_argument("--port", type=int, help="PE MCP port (defaults to PMX_MCP_PORT or 38731)")
    parser.add_argument("--timeout", type=float, default=300, help="Seconds to wait for native Fix")
    args = parser.parse_args()
    try:
        report = validate_cases(args.model, args.motion, args.cases, args.output_dir,
                                port=args.port, timeout=args.timeout)
    except (OSError, ValueError, RuntimeError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{report['case_count']} cases, one native Fix, {report['bone_key_count']} bone keys.")
    print(args.output_dir.resolve() / "report.json")
