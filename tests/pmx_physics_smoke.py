"""Run both audition rounds from another directory using the bundled three-link PMX."""
import hashlib
import json
import os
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
        env = dict(os.environ, SKIRT_MOTION_DIR=str(work / "builtin"))

        def run(*args, success=True):
            process = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/pmx_physics.py"), *args],
                                     cwd=work, env=env, capture_output=True, encoding="utf-8", timeout=180)
            result = json.loads(process.stdout)
            assert (process.returncode == 0) == success and result["ok"] == success, result
            return result

        setup = ("start", model.name, "--type", "skirt", "--chains", "chains.json", "--session", "run",
                 "--grid", "3", "--motion", "turn", "--motion", "knee")
        first = run(*setup)
        baseline = first["cells"][-1]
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
        assert hashlib.sha256((work / "result.pmx").read_bytes()).hexdigest() == applied["sha256"]
        assert run("apply", "run", "--pick", center["title"], "--out", "result.pmx") == applied
        assert run("show", "run")["next"] is None
        run("apply", "run", "--pick", center["title"], "--out", model.name, success=False)
        assert hashlib.sha256(model.read_bytes()).digest() == source_hash
        with model.open("ab") as stream:
            stream.write(b"changed")
        run("refine", "run", "--pick", "A1", success=False)
    print("PMX physics smoke passed")


if __name__ == "__main__":
    main()
