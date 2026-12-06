"""Check PMX spring, damping and mass isolation on a skinned fork."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import traditional_law
from pmx_physics.backends.skirt.rigging import load_pmx


def main():
    chains = [[1, 2, 3], [4, 5, 6]]
    baseline = dict(stiffness_root=.56, stiffness_tip=.32, damping_root=.60,
                    damping_tip=.42, mass_root=1., mass_tip=1.)
    variants = (baseline, dict(baseline, stiffness_root=.96, stiffness_tip=.82),
                dict(baseline, damping_root=.14, damping_tip=.04),
                dict(baseline, mass_root=2.2, mass_tip=6.))
    with TemporaryDirectory(prefix="pmx-traditional-") as staging:
        work = Path(staging)
        source = fixture(work)
        reference = load_pmx(source)
        records = []
        for i, params in enumerate(variants):
            target = work / f"trial-{i}.pmx"
            report = traditional_law.build_model(source, target, chains, {}, params)
            model = load_pmx(target)
            assert skin(model) == skin(reference) and model.faces == reference.faces
            assert all((a.name, a.parent, a.location) == (b.name, b.parent, b.location)
                       for a, b in zip(reference.bones, model.bones, strict=True))
            assert report["rest_guides"] == 0
            fitted = [j for j in model.joints if j.name.startswith("LH:")]
            assert len(fitted) == 9
            children = {j.dest_rigid: j for j in fitted}
            settings = []
            for strand, path in zip(report["stations"], [*chains, [7,8,9]], strict=True):
                previous = None
                for row, bone in zip(strand, path, strict=True):
                    rigid_id = row["rigid"]
                    body = model.rigids[rigid_id]
                    joint = children[rigid_id]
                    assert row["covered_bones"] == [bone] and body.bone == bone
                    assert body.mode == 2 and body.collision_group_mask == 0
                    assert math.isclose(body.size[0]/(2*body.size[0]+body.size[1]), .16, rel_tol=1e-6)
                    if previous is None:
                        mount = model.rigids[joint.src_rigid]
                        assert mount.mode == 0 and mount.bone == model.bones[bone].parent
                    else:
                        assert joint.src_rigid == previous
                    assert joint.minimum_location == joint.maximum_location
                    assert not any(joint.spring_constant) and all(k > 0 for k in joint.spring_rotation_constant)
                    assert joint.minimum_rotation[0] < 0 < joint.maximum_rotation[0]
                    settings.append((body.mass, body.velocity_attenuation,
                                     joint.maximum_rotation[0], joint.spring_rotation_constant[0]))
                    assert body.velocity_attenuation == body.rotation_attenuation
                    previous = rigid_id
            for group in report["sibling_mass_groups"]:
                assert len({model.rigids[i].mass for i in group["rigids"]}) == 1
            records.append(settings)
        for center, hard, low_drag, heavy in zip(*records, strict=True):
            assert hard[:2] == center[:2] and hard[2] < center[2] and hard[3] > 5*center[3]
            assert low_drag[1] < center[1] and low_drag[0] == center[0] and low_drag[2:] == center[2:]
            assert heavy[0] > center[0] and heavy[1:] == center[1:]
    print("Traditional adjacent joints, independent controls, intact fork and original weights passed")


if __name__ == "__main__":
    main()
