"""Verify independent hair topology, untouched skinning, and legacy session routing."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/fixtures"))
from build_three_link import make
from pmx_physics import session
from pmx_physics.__main__ import parser
from pmx_physics.backends.skirt.rigging import _write, load_pmx
from pmx_physics.profiles import profile


def fixture(work):
    seed = work / "unmodified.pmx"
    make(seed, {"LockA": None, "LockB": None, "CardA": None, "Other": None})
    model = load_pmx(seed)
    model.bones[0].name = "頭"
    for i, name in enumerate(("TwinHair_A", "TwinHair_B", "TwinHairClips_A")):
        for depth in range(3):
            bone = model.bones[1 + i * 3 + depth]
            suffix = "_L" if i < 2 else ""
            bone.name = f"{name}_{depth+1:02}{suffix}"
    model.bones[7].parent = 1  # One authored attachment from the fine lock to its support.
    # Start with unwanted joints across the two main locks and from mid-card to mid-lock.
    # Existing rigids are ordered anchor/A/B/C for each chain.
    for a, b in ((2, 6), (6, 10)):
        bad = deepcopy(model.joints[0])
        bad.name, bad.src_rigid, bad.dest_rigid = f"old-seam-{a}-{b}", a, b
        model.joints.append(bad)
    # A real mixed weight exposes builders that discard secondary influences.
    weight = model.vertices[0].weight
    weight.type, weight.bones, weight.weights = 1, [1, 4], [.37]
    source = work / "hair.pmx"
    _write(model, source, seed)
    return source


def skin(model):
    return [(v.weight.type, list(v.weight.bones), list(v.weight.weights)) for v in model.vertices]


def args_for(work, name, mode=None):
    argv = ["start", str(work / "hair.pmx"), "--type", "long_hair", "--session", str(work / name),
            "--chains", str(work / "selection.json"), "--grid", "2", "--gravity", "0"]
    if mode:
        argv += ["--strands", mode]
    return parser(argv).parse_args(argv)


def setup(work, name, mode=None):
    folder = work / name
    with session.lock_session(folder):
        return session.setup(args_for(work, name, mode), folder)


def main():
    with TemporaryDirectory(prefix="pmx-independent-hair-") as temp:
        work = Path(temp)
        model_path = fixture(work)
        chains = [[1, 2, 3], [4, 5, 6]]
        (work / "selection.json").write_text(json.dumps(chains), encoding="utf-8")
        src = load_pmx(model_path)
        source_hash = session.digest(model_path)
        cfg = setup(work, "new", "independent")
        assert cfg["layout"] == "independent" and cfg["options"]["lift_support"] is False
        session.validate_inputs(cfg)
        backend = profile("long_hair", cfg["layout"])
        output = work / "fitted.pmx"
        backend.rigging.build_model(model_path, output, chains, cfg["options"], backend.candidates(3)[4]["params"])
        fitted = load_pmx(output)
        assert src.faces == fitted.faces and skin(src) == skin(fitted)
        assert [v.co for v in src.vertices] == [v.co for v in fitted.vertices]
        dynamic = [r for r in fitted.rigids if r.mode and r.bone in range(1, 10)]
        assert sorted(r.bone for r in dynamic) == list(range(1, 10))
        # Each undirected pair below is an actual dynamic-to-dynamic joint. An
        # attachment to bone 1 is permitted only for the root of the fine lock.
        dynamic_joints = []
        for j in fitted.joints:
            a, b = fitted.rigids[j.src_rigid], fitted.rigids[j.dest_rigid]
            if a.mode and b.mode and (a.bone in range(1, 10) or b.bone in range(1, 10)):
                dynamic_joints.append(tuple(sorted((a.bone, b.bone))))
        assert sorted(dynamic_joints) == [(1, 2), (1, 7), (2, 3), (4, 5), (5, 6), (7, 8), (8, 9)], dynamic_joints
        assert all(not (a.collision_group_mask & (1 << b.collision_group_number) and
                        b.collision_group_mask & (1 << a.collision_group_number)) for a in dynamic for b in dynamic)
        # Previously shipped linked sessions have no layout key and retain the
        # original fitting fingerprint. Opening one with no flag must preserve it.
        legacy = setup(work, "legacy", "linked")
        assert "layout" not in legacy and "lift_support" not in legacy["options"]
        session.validate_inputs(legacy)
        session.validate_inputs(legacy, export=True)
        assert setup(work, "legacy") == legacy
        for folder, mode in (("legacy", "independent"), ("new", "linked")):
            try:
                setup(work, folder, mode)
            except ValueError as exc:
                assert "会话已有其他模型或设置" in str(exc), exc
            else:
                raise AssertionError(f"{folder} session accepted incompatible layout {mode}")
        assert session.digest(model_path) == source_hash
    print("Independent hair topology and legacy sessions passed")


if __name__ == "__main__":
    main()
