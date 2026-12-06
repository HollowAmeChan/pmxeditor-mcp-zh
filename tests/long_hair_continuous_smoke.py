"""Check the written limits on every authored bone, including branch tips."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import continuous_law
from pmx_physics.backends.skirt.rigging import load_pmx


def main():
    with TemporaryDirectory(prefix="pmx-continuous-hair-") as staging:
        work = Path(staging)
        source = fixture(work)
        source_model = load_pmx(source)
        options = dict(base_params=dict(stiffness=.54, damping=.63, mass=1.05), radius_ratio=.16)
        params = dict(max_angle=15., tip_slack=.65, restore_rate=5., release_power=2.5)
        selection = [[1,2,3],[4,5,6]]
        out = work / "continuous.pmx"
        report = continuous_law.build_model(source, out, selection, options, params)
        model = load_pmx(out)
        assert model.faces == source_model.faces and skin(model) == skin(source_model)
        assert [b.parent for b in model.bones] == [b.parent for b in source_model.bones]
        joints = {j.name: j for j in model.joints}
        assert report["guard_joints"] == report["end_windows"] == 9
        for strand, path in zip(report["stations"], [*selection,[7,8,9]], strict=True):
            assert [r["covered_bones"] for r in strand] == [[b] for b in path]
            root_ratio = .7 * math.sin(math.radians(7.5))
            for row in strand:
                body = model.rigids[row["rigid"]]
                pre,label = body.name.rsplit(":",1)
                local = joints[pre + ":J" + label]
                guard = joints[pre + ":Guard" + label]
                end = joints[pre + ":EndWindow" + label]
                assert model.rigids[guard.src_rigid].bone == 0 and guard.src_rigid == end.src_rigid
                assert guard.dest_rigid == end.dest_rigid == row["rigid"]
                d = row["constraint_depth"]
                assert not row["swing_free"]
                assert math.isclose(math.degrees(local.maximum_rotation[0]), 15.*(.18+.82*d), rel_tol=1e-6)
                progress = d**2.5
                total = 15.+(80.-15.)*progress
                assert math.isclose(math.degrees(guard.maximum_rotation[0]), total, rel_tol=1e-6)
                assert local.minimum_rotation[0] == -local.maximum_rotation[0]
                assert guard.minimum_rotation[0] == -guard.maximum_rotation[0]
                assert guard.minimum_rotation[1] > guard.maximum_rotation[1]
                assert all(lo > hi for lo,hi in zip(guard.minimum_location,guard.maximum_location))
                assert all(lo > hi for lo,hi in zip(end.minimum_rotation,end.maximum_rotation))
                width = row["end_window_arc"] * (root_ratio + (.65 - root_ratio)*progress)
                assert all(math.isclose(w,width,rel_tol=1e-6) for w in end.maximum_location)
                assert all(math.isclose(w,-width,rel_tol=1e-6) for w in end.minimum_location)
                assert not any(guard.spring_constant + end.spring_constant)
                assert not any(guard.spring_rotation_constant + end.spring_rotation_constant)
                assert math.isclose(row["return_stiffness"],body.mass*25.*(1.-d),rel_tol=1e-6)
            assert all(a["end_window_ratio"] <= b["end_window_ratio"] for a,b in zip(strand,strand[1:]))
            first = strand[0]
            start = source_model.bones[path[0]]
            expected_arc = math.dist(start.location, source_model.bones[path[1]].location)
            if path[0] != 7:
                expected_arc += math.dist(start.location, source_model.bones[start.parent].location)
            assert math.isclose(first["end_window_arc"], expected_arc)
        try:
            continuous_law.build_model(source,work/"invalid.pmx",selection,options,dict(params,release_power=.5))
        except ValueError:
            pass
        else:
            raise AssertionError("release_power below 1")
        for invalid in (dict(angle_curve=[[0,0],[1,"free"]]), dict(return_curve=[[0,1],[1,1]])):
            try:
                continuous_law.build_model(source,work/"invalid.pmx",selection,dict(options,**invalid),params)
            except ValueError:
                pass
            else:
                raise AssertionError(invalid)
        assert not (work/"invalid.pmx").exists()
    print("Continuous swing, endpoint and depth return curves passed for all authored segments and tips")


if __name__ == "__main__":
    main()
