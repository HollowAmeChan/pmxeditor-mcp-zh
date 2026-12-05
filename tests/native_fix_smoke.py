"""Compare native three-link Fix results, or verify saved results without starting PE."""
import argparse
import math
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

BONES = ("boneA", "boneB", "boneC")
CASES = ("free", "locked", "narrow", "medium", "wide")
DRIVE_KEYS = ((0, 0), (20, 0), (30, 36), (40, -24), (52, 0), (88, 0))
KEY = struct.Struct("<15sI3f4f64x")


def drive(path):
    rows = []
    curve = bytes(([20] * 8 + [107] * 8) * 4)
    for frame, angle in DRIVE_KEYS:
        theta = math.radians(angle) / 2
        rows.append(struct.pack("<15sI3f4f64s", b"root", frame, 0, 0, 0,
                                0, 0, math.sin(theta), math.cos(theta), curve))
    path.write_bytes(struct.pack("<30s20sI", b"Vocaloid Motion Data 0002", b"three-link", len(rows))
                     + b"".join(rows) + bytes(20))


def read_tracks(path):
    data = path.read_bytes()
    if len(data) < 54 or data[:30].rstrip(b"\0") != b"Vocaloid Motion Data 0002":
        raise ValueError(f"{path}: expected VMD 0002")
    count, = struct.unpack_from("<I", data, 50)
    end = 54 + count * KEY.size
    if end > len(data):
        raise ValueError(f"{path}: truncated bone key table")
    tracks = {}
    for raw, frame, x, y, z, qx, qy, qz, qw in KEY.iter_unpack(memoryview(data)[54:end]):
        name = raw.partition(b"\0")[0].decode("cp932")
        track = tracks.setdefault(name, {})
        if frame in track:
            raise ValueError(f"{path}: duplicate {name} frame {frame}")
        position, quat = (x, y, z), (qx, qy, qz, qw)
        if not all(map(math.isfinite, (*position, *quat))) or math.hypot(*quat) < 1e-8:
            raise ValueError(f"{path}: invalid transform for {name} at frame {frame}")
        track[frame] = position, quat
    return tracks


def validate(path, bones):
    tracks = read_tracks(path)
    if set(tracks) != {"root", *bones} or set(tracks["root"]) != {frame for frame, _ in DRIVE_KEYS}:
        raise ValueError(f"{path}: unexpected tracks or driving keys")
    expected = set(range(89))
    for bone in bones:
        if set(tracks[bone]) != expected:
            raise ValueError(f"{path}: expected frames 0..88 on {bone}")
    return tracks


def angle_between(a, b):
    norm = math.sqrt(sum(v * v for v in a) * sum(v * v for v in b))
    cosine = abs(sum(x * y for x, y in zip(a, b))) / norm
    return math.degrees(2 * math.acos(min(1.0, cosine)))


def verify(folder, motion=None):
    source = validate(motion or folder / "drive.vmd", ())["root"]
    free = validate(folder / "free.vmd", BONES)
    locked = validate(folder / "locked.vmd", BONES)
    for label, tracks in (("free", free), ("locked", locked)):
        for frame, (pos, quat) in source.items():
            baked_pos, baked_quat = tracks["root"][frame]
            if math.dist(pos, baked_pos) > 1e-5 or angle_between(quat, baked_quat) > .001:
                raise ValueError(f"{label}: driving root changed at frame {frame}")
    for name in BONES:
        difference, frame = max((angle_between(q, locked[name][f][1]), f) for f, (_, q) in free[name].items())
        if difference <= 1.0:
            raise RuntimeError(f"{name}: free and locked tracks differ by only {difference:.3f} degrees.")
        print(f"{name}: 89 keys, peak free/locked rotation difference {difference:.2f} degrees at frame {frame}.")
    print("Both native exports have 273 keys (6 root keys and 89 on each of the three moving bones).")


def verify_packed(folder, path):
    names = [case + axis for case in CASES for axis in "ABC"]
    packed = validate(path, names)
    mismatches = []
    for case in CASES:
        reference = validate(folder / (case + ".vmd"), BONES)
        angles, distances = [], []
        for bone, packed_name in [("root", "root"), *zip(BONES, (case + suffix for suffix in "ABC"))]:
            for frame, (position, quat) in reference[bone].items():
                actual_position, actual_quat = packed[packed_name][frame]
                angles.append(angle_between(quat, actual_quat))
                distances.append(math.dist(position, actual_position))
        angle, distance = max(angles), max(distances)
        print(f"{case}: peak local angle error {angle:.7f} degrees, position error {distance:.8f} PMX units")
        if angle > .001 or distance > .00001:
            mismatches.append(case)
    if mismatches:
        raise RuntimeError("Packed and individual Fix differ beyond tolerance in: " + ", ".join(mismatches))


def run(folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from pe_bake import bake

    model = Path(__file__).resolve().parent / "fixtures/three-link.pmx"
    motion = folder / "drive.vmd"
    drive(motion)
    locked_joints = [{"index": i, "angle_low": [0, 0, 0], "angle_high": [0, 0, 0]} for i in range(len(BONES))]
    for name, patch in (("free", None), ("locked", {"joints": locked_joints})):
        output = folder / (name + ".vmd")
        job = bake(model, motion, output, patch)
        if job["bytes"] != output.stat().st_size or job["bone_key_count"] != 273:
            raise RuntimeError(f"Unexpected native export: {job}")
    verify(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output-dir", type=Path, help="Retain test files in a new directory")
    mode.add_argument("--verify-dir", type=Path, help="Check existing drive.vmd, free.vmd and locked.vmd offline")
    parser.add_argument("--drive", type=Path, help="Input motion for offline verification; defaults to DIR/drive.vmd")
    parser.add_argument("--verify-packed", type=Path,
                        help="Also compare a packed five-case Fix to five individual exports in --verify-dir")
    args = parser.parse_args()
    if (args.verify_packed or args.drive) and not args.verify_dir:
        parser.error("--verify-packed and --drive require --verify-dir")
    if args.verify_dir:
        verify(args.verify_dir, args.drive)
        if args.verify_packed:
            verify_packed(args.verify_dir, args.verify_packed)
    elif args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        run(args.output_dir.resolve())
    else:
        with TemporaryDirectory() as dest:
            run(Path(dest))
