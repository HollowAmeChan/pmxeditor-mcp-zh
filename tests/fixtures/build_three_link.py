"""Generate co-located, collision-isolated three-link PMX test rigs for native PE Fix."""
import argparse
import json
import math
from pathlib import Path
import struct


DIRECTORY = Path(__file__).resolve().parent
ORIGIN = (0., 10., 0.)
ZERO = (0., 0., 0.)
FREE = ((-.01, -.01, -1.), (.01, .01, 1.))


def case_limits(patch):
    angles = [FREE] * 3
    if patch is None:
        return angles
    if set(patch) != {"joints"}:
        raise ValueError("Three-link packing supports Joint angle limits only.")
    used = set()
    for row in patch["joints"]:
        if set(row) != {"index", "angle_low", "angle_high"}:
            raise ValueError("Supply index, angle_low and angle_high for each edited Joint.")
        i = row["index"]
        if type(i) is not int or i not in range(3) or i in used:
            raise ValueError(f"Invalid or duplicate Joint index {i}")
        low, high = row["angle_low"], row["angle_high"]
        if len(low) != 3 or len(high) != 3 or not all(math.isfinite(x) for x in [*low, *high]):
            raise ValueError(f"Expected two finite angle triples for Joint {i}.")
        if any(lo > hi for lo, hi in zip(low, high)):
            raise ValueError(f"Joint {i} has a lower limit above its upper limit.")
        angles[i] = (low, high)
        used.add(i)
    return angles


def make(path, cases):
    bones = [("root", ORIGIN, -1)]
    vertices, bodies, joints = [], [], []
    for prefix, patch in cases.items():
        if not prefix.isascii() or not prefix.isalnum() or len(prefix) > 14:
            raise ValueError("Case names must be 1..14 ASCII letters or digits to fit the VMD track field.")
        limits = case_limits(patch)
        parent = 0
        previous = len(bodies)
        bodies.append((prefix + "Anchor", 0, ORIGIN, False))
        for i, suffix in enumerate("ABC"):
            pos = (i, 10 - i, 0.)
            bone = len(bones)
            name = prefix + suffix
            bones.append((name, pos, parent))
            parent = bone
            body = len(bodies)
            bodies.append((name, bone, (i + .5, 9.5 - i, 0.), True))
            joints.append((name, previous, body, pos, limits[i]))
            previous = body
            for x, y, z in ((0., 0., 0.), (.05, 0., 0.), (1., -1., .04)):
                vertices.append(((pos[0] + x, pos[1] + y, z), bone))

    data = bytearray(b"PMX ")

    def put(fmt, *args):
        data.extend(struct.pack("<" + fmt, *args))

    def string(value):
        raw = value.encode("utf-8")
        put("i", len(raw))
        data.extend(raw)

    def names(value):
        string(value)
        string(value)

    put("fB8B", 2., 8, 1, 0, 4, 4, 4, 4, 4, 4)
    names(path.stem)
    names("Original synthetic three-link physics test.")
    put("i", len(vertices))
    for pos, bone in vertices:
        put("8fBif", *pos, 0., 0., 1., 0., 0., 0, bone, 1.)
    put("i", len(vertices))
    for i in range(len(vertices)):
        put("i", i)
    put("ii", 0, 1)  # No textures, one material.
    names("indicator")
    put("11fB5f", .2, .5, .9, 1., *ZERO, 0., *ZERO, 0x0f, 0., 0., 0., 1., 1.)
    put("iiBBB", -1, -1, 0, 1, 0)
    string("")
    put("i", len(vertices))
    put("i", len(bones))
    for name, pos, parent in bones:
        names(name)
        put("3fiiH3f", *pos, parent, 0, 0x001e, 1., -1., 0.)
    put("ii", 0, 2)  # No morphs. Two display groups.
    names("Root")
    put("BiBi", 1, 1, 0, 0)
    names("Physics")
    put("Bi", 0, len(bones) - 1)
    for i in range(1, len(bones)):
        put("Bi", 0, i)
    put("i", len(bodies))
    for name, bone, pos, dynamic in bodies:
        names(name)
        put("iBHB", bone, 0, 0, 0)  # Group 0; empty collision mask; sphere.
        put("14fB", .2, 0., 0., *pos, *ZERO, .03 if dynamic else 0., .7, .7, 0., 0., dynamic)
    put("i", len(joints))
    for name, a, b, pos, (low, high) in joints:
        names(name)
        put("Bii", 0, a, b)
        put("24f", *pos, *ZERO, *ZERO, *ZERO, *low, *high, *ZERO, *ZERO)
    path.write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DIRECTORY / "three-link-cases.json")
    parser.add_argument("--output", type=Path, help="Write just the packed model to this PMX path")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if not isinstance(cases, dict) or not cases:
        parser.error("Expected a nonempty object mapping case names to Joint patches.")
    if not args.output:
        make(DIRECTORY / "three-link.pmx", {"bone": None})
    make(args.output or DIRECTORY / "three-link-five-cases.pmx", cases)
