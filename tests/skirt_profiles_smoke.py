"""Round-trip root/tip profiles on unequal-length panels, including transverse joints."""
import copy
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pmx_physics.backends.skirt import rigging


def main():
    fixture = ROOT / "tests/fixtures/three-link.pmx"
    source = rigging.load_pmx(fixture)
    for i, y in enumerate((10., 9., 6.), start=1):
        bone = source.bones[i]
        bone.location = (0., y, 0.)
        bone.displayConnection = (0., -2., 0.)
        other = copy.deepcopy(bone)
        other.name = other.name_e = bone.name + "_right"
        other.parent = 0 if i == 1 else i + 2
        other.location = (1., y, 0.)
        source.bones.append(other)
    chains = [[1, 2, 3], [4, 5, 6]]
    lengths = np.array([1., 3., 2.])
    # Distances between the three segment midpoints are 2 and 2.5.
    u = np.array([0., 4. / 9., 1.])
    profile = dict(stiffness_root=1., stiffness_tip=0., damping_root=.1, damping_tip=.9,
                   mass_root=.2, mass_tip=5.)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        input_pmx = work / "unequal.pmx"
        rigging._write(source, input_pmx, fixture)

        def fit(label, params):
            out = work / (label + ".pmx")
            rigging.build_model(input_pmx, out, chains, {"closed": False, "horizontal": "knee_dense"}, params)
            model = rigging.load_pmx(out)
            bodies = {r.name.split(":")[-1]: r for r in model.rigids}
            joints = {j.name.split(":")[-1]: j for j in model.joints}
            return bodies, joints

        bodies, joints = fit("profile", profile)
        legacy, legacy_joints = fit("scalar", {"stiffness": .3, "damping": .7})
        _, remassed_joints = fit("change_mass", dict(profile, mass_root=5., mass_tip=.2))
        for i, t in enumerate(u):
            body = bodies[f"Skirt0.{i}"]
            expected_mass = .07 * lengths[i] * (.2 + 4.8 * t)
            np.testing.assert_allclose(body.mass, expected_mass)
            np.testing.assert_allclose(body.velocity_attenuation, .08 + .90 * (.1 + .8 * t))
            np.testing.assert_allclose(body.rotation_attenuation, .12 + .87 * (.1 + .8 * t))
            np.testing.assert_allclose(math.degrees(joints[f"V0.{i}"].maximum_rotation[0]), 2.5 + 49.5 * t ** 1.35)
            np.testing.assert_allclose(math.degrees(joints[f"H0.{i}"].maximum_rotation[0]), 4. + 41. * t)
            np.testing.assert_allclose(legacy[f"Skirt0.{i}"].mass, .07 * lengths[i] * (1. - .2 * i))
            np.testing.assert_allclose(legacy[f"Skirt0.{i}"].velocity_attenuation, .22 + .72 * .7)
            np.testing.assert_allclose(math.degrees(legacy_joints[f"V0.{i}"].maximum_rotation[0]), 36. - 25. * .3)
        assert len([n for n in joints if n.startswith("Support")]) == 6
        assert not any(n.startswith("Support") for n in legacy_joints)
        knees = [j for name, j in joints.items() if name.startswith("X")]
        assert len(knees) == 2
        # The fallback knee height is closest to the interval between the last two rows.
        for joint in knees:
            np.testing.assert_allclose(math.degrees(joint.maximum_rotation[0]), 7. + 37. * (u[1] + u[2]) / 2.)
        for name, joint in joints.items():
            assert joint.spring_constant == remassed_joints[name].spring_constant
            assert joint.spring_rotation_constant == remassed_joints[name].spring_rotation_constant

    _, single = rigging._segment_settings([1.], profile)
    assert [single[name][0] for name in ("stiffness", "damping", "mass")] == [1., .1, .2]
    for bad in ({"mass_tip": 0.}, {"mass_root": float("inf")}, {"stiffness_tip": 1.1}, {"damping_tip": -.1}):
        try:
            rigging._segment_settings(lengths, bad)
        except ValueError:
            continue
        raise AssertionError(f"Invalid profile accepted: {bad}")
    print("PMX skirt segment profiles passed")


if __name__ == "__main__":
    main()
