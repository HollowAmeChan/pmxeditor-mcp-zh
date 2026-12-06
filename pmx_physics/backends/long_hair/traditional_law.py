"""Fit adjacent PMX spring joints to individually weighted, original hair strands."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import card_balance, depth_law, sparse
from ..skirt.rigging import _write, load_pmx


prepare_preview = sparse.prepare_preview


def _fit(model, report, params):
    profiles = sparse._profiles(params)
    joints = {joint.name: joint for joint in model.joints}
    by_id = {}
    for strand in report["stations"]:
        for row in strand:
            rigid_id = row["rigid"]
            by_id[rigid_id] = row
            body = model.rigids[rigid_id]
            depth = row["constraint_depth"]
            values = {key: root + (tip-root)*depth for key, (root, tip) in profiles.items()}
            damping, hardness = values["damping"], values["stiffness"]

            # Use the initial, unit-mass-multiplier inertia about the bone head.
            # Changing the candidate mass therefore changes the response to the
            # same joint torque. Physical spring coefficients grow with segment
            # length and mass; short, light secondary strands get smaller values.
            inertia = card_balance._pivot_inertia(body)
            frequency = 4. * 25.**hardness
            spring = inertia * frequency**2
            swing = 1. + 45.*(1.-hardness)**1.5
            twist = .25*swing
            prefix, label = body.name.rsplit(":", 1)
            joint = joints[prefix + ":J" + label]
            upper = tuple(map(math.radians, (swing, twist, swing)))
            joint.maximum_rotation = upper
            joint.minimum_rotation = tuple(-v for v in upper)
            joint.spring_rotation_constant = (spring, .22*spring, spring)
            body.velocity_attenuation = body.rotation_attenuation = damping
            mass = body.mass * values["mass"]
            body.mass = mass
            row.update(mass=mass, mass_raw=mass, damping=damping, stiffness=hardness,
                       mass_factor=values["mass"], reference_pivot_inertia=inertia,
                       swing_degrees=swing, swing_free=False, swing_spring=spring)

    # The seed identifies actual sibling groups before detaching their mounts.
    # Keep exact mass parity across forks even when child edges differ in depth.
    for group in report["sibling_mass_groups"]:
        members = group["rigids"]
        mass = sum(by_id[i]["mass_raw"] for i in members) / len(members)
        group["mass"] = mass
        for i in members:
            by_id[i]["mass"] = model.rigids[i].mass = mass
    report.update(topology="traditional_local_springs", limit_kind="adjacent", rest_guides=0)


def build_model(source, out, chains, options, params, *, preview=False):
    dest = Path(out).resolve()
    if dest == Path(source).resolve() or dest.exists():
        raise FileExistsError(f"请指定新的输出 PMX 路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    opts = dict(options, base_params=dict(mass=1., damping=.5, stiffness=.5),
                radius_ratio=.16, lift_support=False)
    if opts.get("main_segments") is None:
        opts["main_segments"] = max(map(len, chains))
    if opts.get("card_segments") is None:
        opts["card_segments"] = len(load_pmx(source).bones)
    with TemporaryDirectory(prefix=".hair-traditional-", dir=dest.parent) as directory:
        seed = Path(directory) / "seed.pmx"
        # Use the same mode-2 hair and kinematic mounts as the previous
        # auditions, adding zero mount-relative guides or angular springs here.
        report = depth_law.build_model(source, seed, chains, opts, dict(
            limit_kind=0, restore_kind=0, max_angle=0., restore_rate=0.), preview=preview)
        model = load_pmx(seed)
        _fit(model, report, params)
        if report["texture_directory"]:
            model.textures = load_pmx(source).textures
        report.update(_write(model, dest, source))
    return report
