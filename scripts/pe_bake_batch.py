"""Bake independent parameter cases, one active job per native PE port."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
from queue import Empty, Queue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"Duplicate JSON field: {key}")
        fields[key] = value
    return fields


def read_cases(path):
    cases = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
    if not isinstance(cases, dict) or not cases:
        raise ValueError("Cases must be a nonempty JSON object {case_name: parameters_or_null}.")
    names = set()
    for name, patch in cases.items():
        if (not re.fullmatch(r"[\w-]+", name) or name.casefold() in names
                or PureWindowsPath(name + ".vmd").is_reserved()):
            raise ValueError(f"Invalid or duplicate output name: {name}")
        if patch is not None and not isinstance(patch, dict):
            raise ValueError(f"Expected an object or null for {name}.")
        names.add(name.casefold())
    return cases


def run(args):
    cases = read_cases(args.cases)
    if any(p < 1 or p > 65535 for p in args.ports) or len(set(args.ports)) != len(args.ports):
        raise ValueError("Supply distinct PE ports in 1..65535.")
    if args.timeout <= 0 or not math.isfinite(args.timeout):
        raise ValueError("Timeout must be finite and positive.")
    for path, suffix in ((args.model, ".pmx"), (args.motion, ".vmd")):
        if not path.is_file() or path.suffix.lower() != suffix:
            raise ValueError(f"Expected an existing {suffix}: {path}")
    if args.compare_with:
        for name in cases:
            if not (args.compare_with / (name + ".vmd")).is_file():
                raise ValueError(f"Reference VMD missing for {name}.")
    args.output.mkdir(parents=True, exist_ok=False)
    ports = args.ports[:len(cases)]
    pending = Queue()
    case_names = list(cases)
    for name in case_names[len(ports):]:
        pending.put(name)
    started = time.perf_counter()
    with TemporaryDirectory() as tmp:
        def worker(port, first_name):
            records = []
            name = first_name
            env = dict(os.environ, PMX_MCP_PORT=str(port), PYTHONIOENCODING="utf-8")
            while True:
                output = args.output / (name + ".vmd")
                cmd = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("pe_bake.py")),
                       str(args.model), str(args.motion), str(output), "--timeout", str(args.timeout)]
                row = {"name": name, "port": port, "start_s": time.perf_counter() - started}
                records.append(row)
                try:
                    if cases[name] is not None:
                        patch = Path(tmp) / (name + ".json")
                        patch.write_text(json.dumps(cases[name]), encoding="utf-8")
                        cmd += ["--parameters", str(patch)]
                    child = subprocess.run(cmd, env=env, encoding="utf-8", capture_output=True)
                    if child.returncode:
                        raise RuntimeError(child.stderr.strip() or f"CLI exited {child.returncode}.")
                    job = json.loads(child.stdout)
                    row.update(bone_keys=job["bone_key_count"], bytes=job["bytes"], sha256=file_hash(output))
                    if "timings_seconds" in job:
                        row["timings_seconds"] = job["timings_seconds"]
                    if job.get("native_timings_seconds"):
                        row["native_timings_seconds"] = job["native_timings_seconds"]
                    if args.compare_with:
                        row["matches_reference"] = row["sha256"] == file_hash(args.compare_with / (name + ".vmd"))
                        if not row["matches_reference"]:
                            row["error"] = "Output differs from its reference VMD."
                except (OSError, ValueError, RuntimeError, KeyError) as error:
                    row["error"] = str(error)
                    # A timed-out native job may still be using this PE.
                    break
                finally:
                    row["end_s"] = time.perf_counter() - started
                try:
                    name = pending.get_nowait()
                except Empty:
                    break
            return records

        with ThreadPoolExecutor(max_workers=len(ports)) as pool:
            assignments = [pool.submit(worker, port, name) for port, name in zip(ports, case_names)]
            results = {r["name"]: r for assignment in assignments for r in assignment.result()}
    ordered = [results.get(name, {"name": name, "error": "No available PE worker."}) for name in cases]
    report = {"wall_s": time.perf_counter() - started, "ports": ports, "cases": ordered}
    (args.output / "batch.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    for row in ordered:
        print(row["name"], row.get("port", "-"), row.get("error") or f'{row["bone_keys"]} bone keys')
    print(f'Elapsed {report["wall_s"]:.3f} s. Report: {args.output / "batch.json"}')
    return int(any("error" in row for row in ordered))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument("motion", type=Path)
    p.add_argument("cases", type=Path, help="JSON mapping of case names to parameter patches; null for baseline")
    p.add_argument("output", type=Path, help="New directory for VMD files and batch.json")
    p.add_argument("--ports", type=int, nargs="+", required=True, help="Dedicated PE instances, one port each")
    p.add_argument("--compare-with", type=Path, help="Check each VMD byte-for-byte against this directory")
    p.add_argument("--timeout", type=float, default=300, help="How long each CLI waits for its native Fix")
    try:
        sys.exit(run(p.parse_args()))
    except (OSError, ValueError) as error:
        p.exit(1, f"{error}\n")
