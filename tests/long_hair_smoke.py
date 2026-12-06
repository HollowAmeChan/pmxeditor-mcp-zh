"""Exercise the long hair CLI on two independent skinned strands and an unrelated chain."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/fixtures"))
from build_three_link import make
from pmx_physics.backends.skirt.rigging import _write, load_pmx


def run(work, *args):
    result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/pmx_physics.py"), *args],
                            cwd=work, capture_output=True, encoding="utf-8", timeout=180)
    payload = json.loads(result.stdout)
    assert result.returncode == 0 and payload["ok"], payload
    return payload


def exercise(layout):
    with TemporaryDirectory(prefix="pmx-long-hair-") as temporary:
        work = Path(temporary)
        initial = work / "chains.pmx"
        make(initial, {"L": None, "R": None, "Extra": None})
        model = load_pmx(initial)
        model.bones[0].name = "頭"
        for i in range(1, 7):
            side = "L" if i <= 3 else "R"
            model.bones[i].name = f"TwinHair_A_0{(i - 1) % 3 + 1}_{side}"
        # Separate the two strips and their original physical counterparts in model space.
        def offset(pos, side):
            return (pos[0] + side, pos[1], pos[2])
        for i, bone in enumerate(model.bones[1:7], 1):
            bone.location = offset(bone.location, 2 if i <= 3 else -2)
        for vertex in model.vertices:
            b = vertex.weight.bones[0]
            if 1 <= b <= 6:
                vertex.co = offset(vertex.co, 2 if b <= 3 else -2)
        for record in [*model.rigids, *model.joints]:
            if record.name.startswith(("L", "R")):
                record.location = offset(record.location, 2 if record.name.startswith("L") else -2)
        src = work / "input.pmx"
        _write(model, src, initial)
        source_hash = hashlib.sha256(src.read_bytes()).digest()
        (work / "selection.json").write_text("[[1,2,3],[4,5,6]]", encoding="utf-8")
        args = ["start", src.name, "--type", "long_hair", "--chains", "selection.json",
                "--session", "hair", "--gravity", "0", "--grid", "2"]
        if layout != "continuous":
            args.extend(["--strands", layout])
        first = run(work, *args)
        assert first.get("layout", "linked") == layout
        assert first["type"] == "long_hair" and first["preview_surface"] == "mesh"
        assert [m["id"] for m in first["compared"]] == ["knee", "sway", "turn", "jump"]
        assert len(first["cells"]) == 4 and Path(first["artifacts"]["comparison"]).is_file()
        # This fixture has no legs. The tiny head translation during a knee lift
        # may fall below the selector's minimum difference between candidates.
        if layout == "linked":
            assert first["selection"]["motions"] == 4
        elif layout == "sparse" or layout == "independent":
            assert 2 <= first["selection"]["motions"] <= 4
        elif layout == "authored":
            assert [cell["params"]["guard_depth"] for cell in first["cells"]] == [.42, .42, .70, .70]
            assert all(cell["params"]["restore_rate"] == 5. for cell in first["cells"])
        elif layout == "traditional":
            settings = [cell["params"] for cell in first["cells"]]
            for params, field in zip(settings[1:], ("damping", "stiffness", "mass")):
                assert {key for key in params if params[key] != settings[0][key]} == {field+"_root", field+"_tip"}
        else:
            assert [cell["params"]["tip_slack"] for cell in first["cells"]] == [.35, .85, .35, .85]
            assert [cell["params"]["release_power"] for cell in first["cells"]] == [1., 1., 3., 3.]
            assert all(cell["params"]["restore_rate"] == 5. for cell in first["cells"])
        for cell in first["cells"]:
            assert set(cell["measurements"]) == {"knee", "sway", "turn", "jump"}
            assert all(m["frames"] == 60 for m in cell["measurements"].values())
            metrics = cell["measurements"]["turn"]["metrics"]
            assert metrics["left_surface_tips"] == metrics["right_surface_tips"] == 1
            assert metrics["head_rotation_deg"] > 170
            assert metrics["left_tip_peak_rms"] > 0 and metrics["right_tip_peak_rms"] > 0
        second = run(work, "refine", "hair", "--pick", "A1", "--grid", "3")
        assert second["cells"][4]["params"] == first["cells"][0]["params"]
        output = work / "selected.pmx"
        receipt = run(work, "apply", "hair", "--pick", "B2", "--out", output.name)
        fitted = load_pmx(output)
        assert receipt["params"] == first["cells"][0]["params"]
        assert (len(fitted.vertices), len(fitted.faces)) == (len(model.vertices), len(model.faces))
        assert [v.weight.bones for v in fitted.vertices] == [v.weight.bones for v in model.vertices]
        original_joints = {j.name: (model.rigids[j.src_rigid].name, model.rigids[j.dest_rigid].name)
                           for j in model.joints if j.name.startswith("Extra")}
        retained = {j.name: (fitted.rigids[j.src_rigid].name, fitted.rigids[j.dest_rigid].name)
                    for j in fitted.joints if j.name in original_joints}
        assert retained == original_joints and len(retained) == 3
        assert hashlib.sha256(src.read_bytes()).digest() == source_hash
    print(f"PMX {layout} long hair CLI smoke passed")


if __name__ == "__main__":
    for layout in ("linked", "independent", "sparse", "authored", "continuous", "traditional"):
        exercise(layout)
