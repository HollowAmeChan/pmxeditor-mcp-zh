"""Round-trip calibration on a mixed-weight model with a real hair fork."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import card_balance, sparse
from pmx_physics.backends.skirt.rigging import load_pmx


def main():
    with TemporaryDirectory(prefix="pmx-card-balance-") as staging:
        folder = Path(staging)
        source = fixture(folder)
        chains = [[1, 2, 3], [4, 5, 6]]
        params = dict(mass_root=1.3, mass_tip=.6, damping_root=.4, damping_tip=.92,
                      stiffness_root=.75, stiffness_tip=.35)
        options = dict(main_segments=3, card_segments=1, base_params=params)
        old = folder / "original-fit.pmx"
        original = sparse.build_model(source, old, chains, options, params)
        reference = {str(row["bone"]): row["mass"] for path in original["stations"][:2] for row in path}
        outputs = {}
        for name, count, rate, cache in (("baseline", 1, 0., None), ("more", 3, 0., None),
                                         ("equal", 3, 1., reference), ("fast", 3, 2.5, reference)):
            path = folder / (name + ".pmx")
            report = card_balance.build_model(source, path, chains, dict(options, reference_main_masses=cache, recovery_mode="angular"),
                                              dict(card_segments=count, recovery=rate))
            outputs[name] = load_pmx(path)
            assert outputs[name].rigids[report["card_mount_bodies"][0]].mode == 0
            assert len(report["stations"][-1]) == count
            assert all(len({outputs[name].rigids[i].mass for i in group["rigids"]}) == 1
                       for group in report["sibling_mass_groups"])
        fitted = load_pmx(old)
        roots = {r.name: r.mass for r in fitted.rigids if ":Strand" in r.name}
        springs = {j.name: j.spring_rotation_constant for j in fitted.joints if ":JStrand" in j.name}
        for model in outputs.values():
            assert skin(model) == skin(fitted) and fitted.faces == model.faces
            assert roots == {r.name: r.mass for r in model.rigids if ":Strand" in r.name}
            assert springs == {j.name: j.spring_rotation_constant for j in model.joints if ":JStrand" in j.name}
        assert [j.spring_rotation_constant for j in outputs["baseline"].joints] == [
            j.spring_rotation_constant for j in fitted.joints]
        models = [outputs[n] for n in ("more", "equal", "fast")]
        for raw, calibrated, faster in zip(*(m.joints for m in models)):
            assert raw.name == calibrated.name == faster.name
            assert raw.minimum_rotation == calibrated.minimum_rotation == faster.minimum_rotation
            assert raw.maximum_rotation == calibrated.maximum_rotation == faster.maximum_rotation
            if ":JCard" in raw.name:
                for k, f in zip(calibrated.spring_rotation_constant, faster.spring_rotation_constant):
                    assert math.isclose(f, k * 2.5**2, rel_tol=2e-7)
            else:
                assert raw.spring_rotation_constant == calibrated.spring_rotation_constant == faster.spring_rotation_constant
        for a, b, c in zip(*(m.rigids for m in models)):
            assert a.name == b.name == c.name
            for field in ("mass", "size", "mode", "bone", "location", "rotation",
                          "velocity_attenuation", "rotation_attenuation", "collision_group_mask"):
                assert getattr(a, field) == getattr(b, field) == getattr(c, field)
        guides = {}
        baseline = folder / "uncoupled.pmx"
        independent = card_balance.build_model(source, baseline, chains, options, dict(card_segments=3,recovery=0))
        base = load_pmx(baseline)
        card = independent["stations"][-1]
        main_rigids = {r["rigid"] for chain in independent["stations"][:2] for r in chain}
        mount = card[0]["parent_rigid"]
        assert mount not in main_rigids
        assert base.rigids[mount].mode == 0 and base.rigids[mount].collision_group_mask == 0
        assert base.rigids[mount].bone == base.bones[card[0]["bone"]].parent
        assert all(base.rigids[r["rigid"]].mode == 2 for r in card)
        assert all(base.bones[r["bone"]].parent == fitted.bones[r["bone"]].parent for r in card)
        assert skin(base) == skin(fitted) and base.faces == fitted.faces
        assert independent["rest_guides"] == 0
        for rate in (1.5, 3.):
            output = folder / f"mount-{rate}.pmx"
            fit = card_balance.build_model(source, output, chains, options, dict(card_segments=3, recovery=rate))
            model = load_pmx(output)
            assert fit["rest_guides"] == 3 and len(model.joints) == len(base.joints) + 3
            for a, b in zip(base.joints, model.joints):
                for field in ("name", "src_rigid", "dest_rigid", "minimum_rotation", "maximum_rotation",
                              "spring_constant", "spring_rotation_constant"):
                    assert getattr(a, field) == getattr(b, field)
            guides[rate] = model.joints[len(base.joints):]
            mount = fit["stations"][-1][0]["parent_rigid"]
            for row, joint in zip(fit["stations"][-1], guides[rate]):
                body = model.rigids[row["rigid"]]
                assert joint.src_rigid == mount and joint.dest_rigid == row["rigid"]
                assert joint.location == body.location
                assert max(joint.maximum_location) < min(joint.minimum_location)
                assert max(joint.maximum_rotation) < min(joint.minimum_rotation)
                assert not any(joint.spring_rotation_constant)
                assert len(set(joint.spring_constant)) == 1
                assert math.isclose(joint.spring_constant[0], body.mass * row["target_position_rate"]**2, rel_tol=1e-6)
            reachable = {row["rigid"] for row in card}
            while True:
                previous = reachable.copy()
                for joint in model.joints:
                    a, b = joint.src_rigid, joint.dest_rigid
                    if a in reachable and model.rigids[b].mode:
                        reachable.add(b)
                    if b in reachable and model.rigids[a].mode:
                        reachable.add(a)
                if previous == reachable:
                    break
            assert reachable.isdisjoint(main_rigids)
        assert all(math.isclose(high.spring_constant[0], 4*low.spring_constant[0], rel_tol=1e-6)
                   for low, high in zip(guides[1.5], guides[3.]))
        assert not list(folder.glob(".card-balance-*"))
    print("Card calibration passed: reference masses, equal forks, free positional guides and angular fallback.")


if __name__ == "__main__":
    main()
