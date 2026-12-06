"""Exercise two-round and optional three-round auditions using the bundled three-link PMX."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="pmx-physics-") as tmp:
        work = Path(tmp)
        model = work / "source.pmx"
        shutil.copyfile(ROOT / "tests/fixtures/three-link.pmx", model)
        source_hash = hashlib.sha256(model.read_bytes()).digest()
        (work / "chains.json").write_text("[[1, 2, 3]]", encoding="utf-8")
        def run(*args, success=True):
            process = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/pmx_physics.py"), *args],
                                     cwd=work, capture_output=True, encoding="utf-8", timeout=180)
            result = json.loads(process.stdout)
            assert (process.returncode == 0) == success and result["ok"] == success, result
            return result

        setup = ("start", model.name, "--type", "skirt", "--chains", "chains.json", "--session", "run", "--grid", "3")
        first = run(*setup)
        assert [motion["label"] for motion in first["compared"]] == ["顶膝", "摇摆", "旋转", "跳跃"]
        assert all(Path(motion["vmd"]).is_file() for motion in first["compared"])
        assert first["selection"]["tested"] == 16 and first["selection"]["selected"] == 9
        assert len({tuple(cell["params"].values()) for cell in first["cells"]}) == 9
        assert all("style" not in cell for cell in first["cells"])
        assert len(first["cells"][0]["params"]) == 6
        baseline = next(c for c in first["cells"] if c["title"] == "B2")
        # A lost still must be rebuilt even though the combined MP4 and physics cache survive.
        still = Path(first["artifacts"]["stills"]["turn"][0])
        still.unlink()
        run(*setup)
        assert still.is_file()
        second = run("refine", "run", "--pick", baseline["title"])
        center = second["cells"][4]
        assert center["params"] == baseline["params"]
        assert center["measurements"]["turn"]["metrics"] == baseline["measurements"]["turn"]["metrics"]
        assert Path(second["artifacts"]["comparison"]).is_file()
        applied = run("apply", "run", "--pick", center["title"], "--out", "result.pmx")
        assert applied["params"] == baseline["params"] and applied["physics"]["bones"] == 3
        assert applied["round"] == 2 and applied["first_pick"] == baseline["title"]
        assert applied["pick"] == center["title"]
        assert hashlib.sha256((work / "result.pmx").read_bytes()).hexdigest() == applied["sha256"]
        assert run("apply", "run", "--pick", center["title"], "--out", "result.pmx") == applied
        assert run("show", "run")["next"] is None
        run("apply", "run", "--pick", center["title"], "--out", model.name, success=False)

        selected = next(c for c in second["cells"] if c["title"] == "C1")
        review_args = ("review", "run", "--pick", selected["title"])
        third = run(*review_args)
        assert third["round"] == 3 and third["grid"] == 3
        assert len(third["cells"]) == 9
        review_center = next(c for c in third["cells"] if c["title"] == "B2")
        assert review_center["params"] == selected["params"]
        for motion in third["compared"]:
            mid = motion["id"]
            assert review_center["measurements"][mid]["metrics"] == selected["measurements"][mid]["metrics"]
            assert Path(third["artifacts"]["motions"][mid]).is_file()
        previous = {tuple(sorted(c["params"].items())) for c in first["cells"] + second["cells"]}
        neighbors = {tuple(sorted(c["params"].items())) for c in third["cells"] if c["title"] != "B2"}
        assert len(neighbors) == 8 and neighbors.isdisjoint(previous)
        assert run(*review_args) == third

        final = next(c for c in third["cells"] if c["title"] == "A3")
        export = ("apply", "run", "--pick", final["title"], "--out", "review-result.pmx")
        reviewed = run(*export)
        assert reviewed["round"] == 3
        assert (reviewed["first_pick"], reviewed["second_pick"], reviewed["pick"]) == (
            baseline["title"], selected["title"], final["title"])
        assert reviewed["params"] == final["params"] and reviewed["physics"]["bones"] == 3
        assert hashlib.sha256((work / "review-result.pmx").read_bytes()).hexdigest() == reviewed["sha256"]
        assert run(*export) == reviewed
        assert hashlib.sha256((work / "result.pmx").read_bytes()).hexdigest() == applied["sha256"]
        assert run("show", "run")["next"] is None
        assert hashlib.sha256(model.read_bytes()).digest() == source_hash
        with model.open("ab") as stream:
            stream.write(b"changed")
        run("refine", "run", "--pick", "A1", success=False)
    print("PMX physics smoke passed")


if __name__ == "__main__":
    main()
