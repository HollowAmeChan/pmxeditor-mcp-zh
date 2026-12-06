"""Round-trip independent upper swing windows, authored stations and depth recovery through PMX."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import authored_law
from pmx_physics.backends.skirt.rigging import load_pmx


def main():
    chains = [[1, 2, 3], [4, 5, 6]]
    options = dict(base_params=dict(stiffness=.54, damping=.63, mass=1.05), radius_ratio=.16)
    params = dict(max_angle=15., guard_depth=1., restore_rate=5.)
    with TemporaryDirectory(prefix="pmx-authored-hair-") as staging:
        work = Path(staging)
        source = fixture(work)
        reference = load_pmx(source)

        def build(name, p, opts=options):
            path = work / (name + ".pmx")
            report = authored_law.build_model(source, path, chains, opts, p)
            model = load_pmx(path)
            assert reference.faces == model.faces and skin(reference) == skin(model)
            assert [b.parent for b in reference.bones] == [b.parent for b in model.bones]
            return model, report

        guarded, report = build("guard", params)
        baseline, local = build("local", dict(params, guard_depth=0))
        relaxed, relaxed_report = build("guards-only", dict(params, restore_rate=0))
        assert report["guard_joints"] > 0 and local["guard_joints"] == 0
        assert report["end_windows"] > 0 and local["end_windows"] == 0
        assert report["rest_guides"] == local["rest_guides"] > 0 and relaxed_report["rest_guides"] == 0
        assert report["guard_joints"] == relaxed_report["guard_joints"]
        tables = [{j.name:j for j in m.joints} for m in (guarded,baseline,relaxed)]
        for strand, path in zip(report["stations"], [*chains, [7,8,9]], strict=True):
            assert [row["bone"] for row in strand] == path
            assert all(row["covered_bones"] == [row["bone"]] for row in strand)
            for row in strand:
                body = guarded.rigids[row["rigid"]]
                prefix, label = body.name.rsplit(":", 1)
                joint_name = prefix + ":J" + label
                assert all(table[joint_name].maximum_rotation == tables[0][joint_name].maximum_rotation
                           for table in tables[1:])
                end_name = prefix + ":EndWindow" + label
                width = row["end_window_radius"]
                if width is None:
                    assert end_name not in tables[0]
                else:
                    end = tables[0][end_name]
                    assert end_name not in tables[1] and end_name in tables[2]
                    assert guarded.rigids[end.src_rigid].bone == 0
                    assert all(math.isclose(v, width, rel_tol=1e-6) for v in end.maximum_location)
                    assert all(math.isclose(v, -width, rel_tol=1e-6) for v in end.minimum_location)
                    assert all(hi < lo for hi, lo in zip(end.maximum_rotation, end.minimum_rotation))
                    assert not any(end.spring_constant) and not any(end.spring_rotation_constant)
                    assert all(math.isclose(v, 2.*c-h, abs_tol=2e-5)
                               for v,c,h in zip(end.location,body.location,guarded.bones[row["bone"]].location))
                    if path[0] == 7 and row == strand[0]:
                        # The fine branch starts at bone 7 on a dynamic lock.
                        # Its permissible travel is measured from stable bone 0.
                        dt = math.dist
                        arc = sum(dt(guarded.bones[a].location,guarded.bones[b].location)
                                  for a,b in ((0,1),(1,7),(7,8)))
                        d = row["constraint_depth"]
                        t = max(0., (d/.3 - .7/.3))
                        expected_width = .7 * math.sin(math.radians(7.5)) * arc * (1. + 3*t*t*(3-2*t))
                        assert math.isclose(expected_width, width, rel_tol=1e-6)
                guard_name = prefix + ":Guard" + label
                if row["guard_degrees"] is None:
                    assert guard_name not in tables[0]
                    continue
                j = tables[0][guard_name]
                assert guard_name not in tables[1] and guard_name in tables[2]
                assert j.rotation == tables[0][joint_name].rotation == body.rotation
                assert guarded.rigids[j.src_rigid].mode == 0 and guarded.rigids[j.src_rigid].bone == 0
                assert j.maximum_rotation[1] < j.minimum_rotation[1]
                assert all(hi < lo for hi, lo in zip(j.maximum_location, j.minimum_location))
                assert not any(j.spring_constant) and not any(j.spring_rotation_constant)
                assert math.isclose(math.degrees(j.maximum_rotation[0]), row["guard_degrees"], rel_tol=1e-6)
        assert len(guarded.joints) - len(baseline.joints) == report["guard_joints"] + report["end_windows"]
        assert any(r["guard_degrees"] is not None for r in report["stations"][-1])
        curve = authored_law.DEFAULT_ANGLE_CURVE
        assert authored_law._swing_gain(curve, .95) == 1.
        assert authored_law._swing_gain(curve, .96) == "free"
        _, reduced = build("explicit-cap", params, dict(options, main_segments=2, card_segments=1))
        assert [len(path) for path in reduced["stations"]] == [2,2,1]
        try:
            build("constant", params, dict(options, return_curve=[[0.,1.],[1.,1.]]))
        except ValueError as e:
            assert "深度" in str(e)
        else:
            raise AssertionError("Positive constant recovery was accepted")
    print("Authored stations, detached angular reference, free axes and depth-only recovery passed")


if __name__ == "__main__":
    main()
