"""Give every original hair segment a finite swing window and distal positional allowance."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import authored_law, depth_law
from ..skirt.rigging import _body, _ends, _joint, _write, load_pmx


DEFAULT_ANGLE_CURVE = ((0., .18), (1., 1.))
DEFAULT_RETURN_CURVE = depth_law.DEFAULT_RETURN_CURVE
prepare_preview = authored_law.prepare_preview


def _fit_envelope(model, report, maximum, tip_slack, release_power):
    root_slack = .7 * math.sin(.5 * math.radians(maximum))
    tip_angle = max(maximum, 80.)
    anchors = {r.bone: i for i, r in enumerate(model.rigids) if r.mode == 0 and not r.collision_group_mask}
    old_bodies = len(model.rigids)
    stations = report["stations"]
    simulated = {b for strand in stations for row in strand for b in row["covered_bones"]}
    count = 0
    for strand_index, strand in enumerate(stations):
        root = strand[0]["bone"]
        reference = authored_law._stable_parent(model, root, simulated)
        # A card branching from an animated main lock can bend only along
        # its own part. Use that span for distances, while continuing to
        # evaluate the release curve at its original global branch depth.
        branch = strand_index >= report["columns"] and reference != model.bones[root].parent
        arc = 0. if branch else authored_law._distance_to_parent(model, root, reference)
        path = [b for row in strand for b in row["covered_bones"]]
        points = _ends(model, path)
        start = 0
        for row in strand:
            stop = start + len(row["covered_bones"])
            arc += sum(math.dist(points[i], points[i+1]) for i in range(start, stop))
            start = stop
            progress = row["constraint_depth"] ** release_power
            ratio = root_slack + progress * (tip_slack - root_slack)
            swing = maximum + progress * (tip_angle - maximum)
            width = ratio * arc
            body = model.rigids[row["rigid"]]
            prefix, label = body.name.rsplit(":", 1)
            if reference not in anchors:
                anchors[reference] = len(model.rigids)
                model.rigids.append(_body(prefix + f":RangeMount{reference}", reference,
                                          model.bones[reference].location, (.05, 0., 0.), 0, 0, 0))
            mount = anchors[reference]
            angular = _joint(prefix + ":Guard" + label, mount, row["rigid"], body.location, 0., swing, 0., 0.)
            angular.rotation = body.rotation
            angular.minimum_location, angular.maximum_location = (1., 1., 1.), (-1., -1., -1.)
            radians = math.radians(swing)
            angular.minimum_rotation, angular.maximum_rotation = (-radians, 1., -radians), (radians, -1., radians)
            end = _joint(prefix + ":EndWindow" + label, mount, row["rigid"], points[stop], width, 0., 0., 0.)
            end.minimum_rotation, end.maximum_rotation = (1., 1., 1.), (-1., -1., -1.)
            model.joints.extend((angular, end))
            count += 1
            row.update(guard_degrees=swing, guard_mount=mount, end_window_ratio=ratio, end_window_arc=arc,
                       end_window_radius=width, release_progress=progress)
    report["new_joints"] += 2 * count
    report["new_rigids"] += len(model.rigids) - old_bodies
    report.update(topology="continuous_hair_windows", guard_joints=count, end_windows=count,
                  tip_slack=tip_slack, release_power=release_power)


def build_model(source, out, chains, options, params, *, preview=False):
    maximum, tip_slack, rate = params["max_angle"], params["tip_slack"], params["restore_rate"]
    power = params.get("release_power", 1.)
    if not depth_law._number(power) or power < 1:
        raise ValueError("连续放宽的曲线指数须为大于等于 1 的有限数值。")
    if not depth_law._number(maximum) or not 0 <= maximum < 180:
        raise ValueError("全链有限角窗的最大角须大于等于 0 且小于 180 度。")
    root_slack = .7 * math.sin(.5 * math.radians(maximum))
    if not depth_law._number(tip_slack) or not root_slack <= tip_slack < 2:
        raise ValueError("末端余量须不小于根部余量且小于从稳定挂点到末端弧长的两倍。")
    angles = depth_law.validate_curve(options.get("angle_curve", DEFAULT_ANGLE_CURVE))
    gains = depth_law.validate_curve(options.get("return_curve", DEFAULT_RETURN_CURVE))
    if rate and len({v for _, v in gains}) == 1 and gains[0][1]:
        raise ValueError("全链角窗只接受随深度变化的回正曲线，或将回正率设为零。")
    opts = dict(options, angle_curve=angles, return_curve=gains, lift_support=False)
    if opts.get("main_segments") is None:
        opts["main_segments"] = max(len(chain) for chain in chains)
    if opts.get("card_segments") is None:
        opts["card_segments"] = len(load_pmx(source).bones)
    dest = Path(out).resolve()
    if dest == Path(source).resolve() or dest.exists():
        raise FileExistsError(f"请指定新的输出 PMX 路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".hair-continuous-", dir=dest.parent) as directory:
        seed = Path(directory) / "seed.pmx"
        report = depth_law.build_model(source, seed, chains, opts, dict(
            limit_kind=2, restore_kind=2, max_angle=maximum, restore_rate=rate), preview=preview)
        model = load_pmx(seed)
        _fit_envelope(model, report, maximum, tip_slack, power)
        if report["texture_directory"]:
            model.textures = load_pmx(source).textures
        report.update(_write(model, dest, source))
    return report
