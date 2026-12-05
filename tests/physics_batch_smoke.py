"""Run against a disposable PE instance. The input PMX only supplies the baseline."""
import argparse
import json
import math
from pathlib import Path
import shutil
import tempfile

import mcp_client as pmx


BODY_FIELDS = {"index", "boneIndex", "mode", "shape", "size", "position", "rotation", "group",
               "passGroup", "mass", "positionDamping", "rotationDamping", "restitution", "friction"}
JOINT_FIELDS = {"index", "kind", "bodyAIndex", "bodyBIndex", "position", "rotation",
                "moveLow", "moveHigh", "angleLow", "angleHigh", "springMove", "springRotate"}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def call(name, **args):
    text, result = pmx.call(name, args)
    if result.get("isError"):
        raise RuntimeError(f"{name} failed: {text}")
    return json.loads(text)


def snapshot():
    bodies = call("list_bodies", include_parameters=True, limit=2)["bodies"]
    joints = call("list_joints", include_parameters=True, limit=1)["joints"]
    check(len(bodies) == 2 and len(joints) == 1, "Fixture requires at least two bodies and one joint.")
    for row in bodies:
        check(BODY_FIELDS <= row.keys(), f"Body {row['index']} lacks full parameters.")
        mask = row["passGroup"]
        check(len(mask) == 16 and all(type(v) is bool for v in mask), "Invalid collision group mask.")
    check(JOINT_FIELDS <= joints[0].keys(), "Joint lacks full parameters.")
    return bodies, joints


def verify_values(state, edits):
    # PMX stores float32. Its rotation/limit conversions may round during a save/reload.
    read_keys = {"position_damping": "positionDamping", "pass_group": "passGroup",
                 "spring_rotate": "springRotate"}
    for rows, changes in zip(state, (edits["bodies"], edits["joints"])):
        by_index = {row["index"]: row for row in rows}
        for change in changes:
            row = by_index[change["index"]]
            for key, expected in change.items():
                actual = row[read_keys.get(key, key)]
                if isinstance(expected, list):
                    equal = len(expected) == len(actual) and all(
                        math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6) for a, b in zip(actual, expected))
                else:
                    equal = math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6)
                check(equal, f"index {row['index']} {key}: expected {expected}, got {actual}")


def verify(model, folder):
    tools = {t["name"]: t for t in pmx.rpc("tools/list")["tools"]}
    schema = tools["set_physics_batch"]["inputSchema"]
    check(schema.get("additionalProperties") is False, "Batch schema permits unknown top-level fields.")
    copy = folder / "working.pmx"
    saved = folder / "roundtrip.pmx"
    shutil.copyfile(model, copy)
    call("open_model", path=str(copy))
    try:
        original = snapshot()
        (first, second), (joint,) = original
        a, b, j = first["index"], second["index"], joint["index"]
        mass = 0.625 if first["mass"] != 0.625 else 0.375
        body_edit = {"index": a, "mass": mass}
        invalid = [
            {"bodies": [body_edit], "jointz": []},
            {"bodies": [body_edit, {"index": b, "group": 16}]},
            {"bodies": [body_edit], "joints": [{"index": j, "spring_rotate": [1, 2]}]},
            {"bodies": [body_edit, body_edit]},
            {"joints": [{"index": j, "spring_rotate": [1, 2, 3]}, {"index": j, "spring_move": [1, 2, 3]}]},
            {"bodies": [{"index": b, "mass": "1"}]},
            {"bodies": [{"index": a, "pass_group": [0] * 16}]},
            {"bodies": [{"index": a, "unrecognized": 1}]},
        ]
        for bad in invalid:
            _, result = pmx.call("set_physics_batch", bad)
            check(result.get("isError"), f"Accepted invalid batch: {bad}")
        check(snapshot() == original, "A rejected batch partially changed the model.")

        mask = list(first["passGroup"])
        group = (first["group"] + 1) % 16
        mask[group] = not mask[group]
        spring = [0.25, 0.5, 0.75]
        if spring == joint["springRotate"]:
            spring.reverse()
        edits = {
            "bodies": [dict(body_edit, position_damping=0.375, pass_group=mask),
                       {"index": b, "group": (second["group"] + 1) % 16, "friction": 0.625}],
            "joints": [{"index": j, "spring_rotate": spring}],
        }
        prior = {
            "bodies": [{"index": a, "mass": first["mass"], "position_damping": first["positionDamping"],
                        "pass_group": first["passGroup"]},
                       {"index": b, "group": second["group"], "friction": second["friction"]}],
            "joints": [{"index": j, "spring_rotate": joint["springRotate"]}],
        }
        result = call("set_physics_batch", **edits)
        check(result["body_indices"] == [a, b] and result["joint_indices"] == [j],
              f"Incorrect indices in edit result: {result}")
        verify_values(snapshot(), edits)
        call("save_model", path=str(saved))
        check(saved.is_file() and saved.stat().st_size > 0, "The temporary PMX was not saved.")
        call("open_model", path=str(saved))
        verify_values(snapshot(), edits)
        call("set_physics_batch", **prior)
        verify_values(snapshot(), prior)
    finally:
        call("open_model", path=str(model))
    check(snapshot() == original, "Reopening the input PMX did not restore the baseline.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="Use PMX_MCP_PORT to select the test instance. The input PMX is reopened on exit.")
    parser.add_argument("model", type=Path, help="local PMX with at least two bodies and one joint")
    model = parser.parse_args().model.resolve()
    if model.suffix.lower() != ".pmx" or not model.is_file():
        parser.error("Expected an existing .pmx file.")
    pmx.start()
    with tempfile.TemporaryDirectory() as folder:
        verify(model, Path(folder))
    print("Verified full parameters, atomic mixed edits, rejection, save/reload and restore.")


if __name__ == "__main__":
    main()
