"""Prove that native exports respond to Joint limits using the two-link fixture."""
import argparse
import math
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pe_bake import bake, call


def drive(path):
    rows = []
    curve = bytes(([20] * 8 + [107] * 8) * 4)
    for frame, angle in [(0, 0), (20, 0), (30, 36), (40, -24), (52, 0), (88, 0)]:
        theta = math.radians(angle) / 2
        rows.append(struct.pack("<15sI3f4f64s", b"root", frame, 0, 0, 0,
                                0, 0, math.sin(theta), math.cos(theta), curve))
    path.write_bytes(struct.pack("<30s20sI", b"Vocaloid Motion Data 0002", b"two-link", len(rows))
                     + b"".join(rows) + bytes(20))


def physical_rotations(path):
    frames = list(range(89))
    result = call("read_vmd_bone_keys", path=str(path), bones=["boneB"], frames=frames)
    keys = {row["frame"]: row["rotation_xyzw"] for row in result["keys"]}
    if len(result["keys"]) != len(frames) or set(keys) != set(frames):
        raise RuntimeError("Missing native boneB keys. The input VMD only animates root.")
    return keys


def angle_between(a, b):
    norm = math.sqrt(sum(v * v for v in a) * sum(v * v for v in b))
    cosine = abs(sum(x * y for x, y in zip(a, b))) / norm
    return math.degrees(2 * math.acos(min(1.0, cosine)))


def run(folder):
    model = Path(__file__).resolve().parent / "fixtures/two-link.pmx"
    motion = folder / "drive.vmd"
    drive(motion)
    rotations = []
    locked_joints = [{"index": i, "angle_low": [0, 0, 0], "angle_high": [0, 0, 0]} for i in range(2)]
    for name, patch in (("free", None), ("locked", {"joints": locked_joints})):
        output = folder / (name + ".vmd")
        job = bake(model, motion, output, patch)
        if job["bytes"] != output.stat().st_size or job["bone_key_count"] != 184:
            raise RuntimeError(f"Unexpected native export: {job}")
        rotations.append(physical_rotations(output))
    first, second = rotations
    difference, frame = max((angle_between(first[f], second[f]), f) for f in first)
    if difference <= 1.0:
        raise RuntimeError(f"Free and locked exports differ by only {difference:.3f} degrees.")
    print(f"Both native Fix files have 184 keys. Peak boneB difference: {difference:.2f} degrees at frame {frame}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Retain test files in a new directory")
    args = parser.parse_args()
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        run(args.output_dir.resolve())
    else:
        with TemporaryDirectory() as dest:
            run(Path(dest))
