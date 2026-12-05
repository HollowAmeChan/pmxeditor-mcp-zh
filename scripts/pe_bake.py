"""Bake a PMX/VMD test case in an already-running native PE instance."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import mcp_client as mcp


def call(tool, **fields):
    text, result = mcp.call(tool, fields)
    if result.get("isError"):
        raise RuntimeError(f"{tool}: {text}")
    return json.loads(text)


def bake(model, motion, output, parameters=None, timeout=300):
    if output.exists():
        raise FileExistsError(output)
    if not output.parent.is_dir():
        raise FileNotFoundError(output.parent)
    mcp.start()
    call("open_model", path=str(model))
    if parameters is not None:
        call("set_physics_batch", **parameters)
    call("preview_load_vmd", path=str(motion))
    job = call("preview_export_fix", path=str(output))
    job_id = job["job_id"]
    deadline = time.monotonic() + timeout
    last_status = None
    while job["status"] not in ("completed", "failed"):
        if job["status"] != last_status:
            print(f'{job_id} {job["status"]}: {job.get("message") or ""}', file=sys.stderr)
            if job.get("staging_path"):
                print(job["staging_path"], file=sys.stderr)
            last_status = job["status"]
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Stopped waiting. Check preview_export_fix with job_id {job_id}.")
        time.sleep(.25)
        job = call("preview_export_fix", job_id=job_id)
    if job["status"] != "completed":
        raise RuntimeError(job.get("message") or "Fix export failed.")
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("motion", type=Path)
    parser.add_argument("output", type=Path, help="New .vmd in an existing output directory")
    parser.add_argument("--parameters", type=Path, help="JSON object with set_physics_batch arguments")
    parser.add_argument("--timeout", type=float, default=300, help="Seconds to wait for PE")
    args = parser.parse_args()
    for path, suffix in ((args.model, ".pmx"), (args.motion, ".vmd")):
        if path.suffix.lower() != suffix or not path.is_file():
            parser.error(f"Expected an existing {suffix} file: {path}")
    if args.output.suffix.lower() != ".vmd" or not (0 < args.timeout < float("inf")):
        parser.error("Supply a .vmd output and a finite positive timeout.")
    try:
        params = json.loads(args.parameters.read_text("utf-8-sig")) if args.parameters else None
        if args.parameters and not isinstance(params, dict):
            raise ValueError("Parameter file must contain a JSON object.")
        job = bake(args.model.resolve(), args.motion.resolve(), args.output.resolve(), params, args.timeout)
    except (OSError, ValueError, RuntimeError, mcp.NotRunning) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(job, ensure_ascii=False))


if __name__ == "__main__":
    main()
