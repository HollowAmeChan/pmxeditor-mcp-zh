"""Run 25 native three-link conditions: five tip masses on five joint-limit settings."""
import argparse
import json
import math
from pathlib import Path
import sys
import time

from pe_bake_batch import run as bake_batch

TESTS = Path(__file__).resolve().parents[1] / "tests"
sys.path.insert(0, str(TESTS))
from native_fix_smoke import BONES, angle_between, validate
from fixtures.build_three_link import make

FIXTURES = TESTS / "fixtures"
MASSES = (.012, .02, .03, .05, .08)


def mass_name(mass):
    return f"mass{round(mass * 1000):03d}"


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def batch(folder, model, patches, ports, timeout):
    cases = folder.with_suffix(".json")
    write_json(cases, patches)
    args = argparse.Namespace(cases=cases, ports=ports, timeout=timeout, model=FIXTURES / model,
                              motion=FIXTURES / "three-link-drive.vmd", compare_with=None, output=folder)
    if bake_batch(args):
        raise RuntimeError(f"Native Fix failed. See {folder / 'batch.json'}")
    return json.loads((folder / "batch.json").read_text(encoding="utf-8"))["wall_s"]


def compare_tracks(packed, reference, case):
    maxima = {"max_local_position_error": 0., "max_local_rotation_error_deg": 0.}
    exact = total = 0
    for bone, label in [("root", "root"), *zip(BONES, (case + s for s in "ABC"))]:
        for frame, expected in reference[bone].items():
            actual = packed[label][frame]
            total += 1
            if expected == actual:
                exact += 1
                continue
            maxima["max_local_position_error"] = max(maxima["max_local_position_error"],
                                                     math.dist(actual[0], expected[0]))
            maxima["max_local_rotation_error_deg"] = max(maxima["max_local_rotation_error_deg"],
                                                        angle_between(actual[1], expected[1]))
    return dict(maxima, compared_keys=total, identical_transforms=exact)


def run(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    limits = json.loads((FIXTURES / "three-link-cases.json").read_text(encoding="utf-8"))
    groups, controls = {}, {}
    for mass in MASSES:
        label = mass_name(mass)
        group = groups.setdefault("all" if args.one_fix else label, [])
        for case, limits_patch in limits.items():
            prefix = f"m{round(mass * 1000):03d}{case}" if args.one_fix else case
            group.append((mass, case, prefix))
            controls[label + "-" + case] = dict(limits_patch or {}, bodies=[{"index": 3, "mass": mass}])
    reference = args.compare_with
    if reference:
        for label in controls:
            if not (reference / (label + ".vmd")).is_file():
                raise ValueError(f"Missing control export {label} in {reference}")
    model = FIXTURES / "three-link-five-cases.pmx"
    if args.one_fix:
        model = root / "three-link-25-cases.pmx"
        make(model, {prefix: limits[case] for _, case, prefix in groups["all"]})
    # Every chain has one anchor followed by three dynamic bodies in proximal order.
    patches = {}
    for label, chains in groups.items():
        bodies = [{"index": 4 * i + 3, "mass": mass} for i, (mass, _, _) in enumerate(chains)]
        patches[label] = {"bodies": bodies}
    ports = args.ports[:len(groups)]
    packed_seconds = batch(root / "packed", model, patches, ports, args.timeout)
    report = {"conditions": len(controls), "packed_bake_s": packed_seconds, "ports": ports,
              "native_fix_count": len(groups), "cases": []}
    if args.serial_control:
        reference = root / "serial"
        serial_seconds = batch(reference, "three-link.pmx", controls, args.ports[:1], args.timeout)
        report.update(serial_bake_s=serial_seconds, bake_speedup=serial_seconds / packed_seconds)
    started = time.perf_counter()
    for label, chains in groups.items():
        packed_names = [prefix + suffix for _, _, prefix in chains for suffix in "ABC"]
        packed = validate(root / "packed" / (label + ".vmd"), packed_names)
        for mass, case, prefix in chains:
            row = {"tip_mass": mass, "angle_limits": case,
                   "dynamic_keys": sum(len(packed[prefix + s]) for s in "ABC")}
            if reference:
                single = validate(reference / (mass_name(mass) + "-" + case + ".vmd"), BONES)
                row.update(compare_tracks(packed, single, prefix))
                row["matches_control"] = (row["max_local_position_error"] <= 1e-5
                                          and row["max_local_rotation_error_deg"] <= .001)
            report["cases"].append(row)
    report["verify_s"] = time.perf_counter() - started
    write_json(root / "sweep.json", report)
    print(f"{len(controls)} conditions; packed native bakes {packed_seconds:.3f}s; "
          f"offline check {report['verify_s']:.3f}s. Results: {root / 'sweep.json'}")
    if "bake_speedup" in report:
        print(f"Serial native bakes {serial_seconds:.3f}s; {report['bake_speedup']:.2f}x throughput.")
    if any(not row.get("matches_control", True) for row in report["cases"]):
        raise RuntimeError("Packed and single-chain native Fix differ beyond tolerance. See sweep.json.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for results and timing reports")
    parser.add_argument("--ports", nargs="+", type=int, required=True, help="One port per dedicated PE instance")
    packing = parser.add_mutually_exclusive_group()
    packing.add_argument("--one-fix", dest="one_fix", action="store_true",
                         help="Pack all 25 independent chains into one native Fix on the first port (default)")
    packing.add_argument("--split", dest="one_fix", action="store_false",
                         help="Distribute five mass variants across the supplied PE ports")
    parser.set_defaults(one_fix=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serial-control", action="store_true", help="Also run all 25 single-chain controls sequentially")
    mode.add_argument("--compare-with", type=Path, help="Check against an existing sweep's serial/ VMD directory")
    parser.add_argument("--timeout", type=float, default=300, help="Maximum wait per native Fix")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
