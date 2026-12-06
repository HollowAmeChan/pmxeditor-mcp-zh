"""Fit local and optional mount-relative swing windows to an authored hair skeleton."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import card_balance, depth_law, sparse
from ..skirt.rigging import _body, _ends, _joint, _write, load_pmx


DEFAULT_ANGLE_CURVE = ((0., .18), (.5, .32), (.75, .62), (.93, 1.), (.96, "free"), (1., "free"))
DEFAULT_RETURN_CURVE = depth_law.DEFAULT_RETURN_CURVE
prepare_preview = sparse.prepare_preview


def _swing_gain(curve, depth):
    # A free knot changes the state at that knot. Interpolate numeric spans
    # only, so the preceding controlled edge stays inside the requested angle.
    for (left, a), (right, b) in zip(curve, curve[1:]):
        if depth == right:
            return b
        if depth < right:
            if a == "free" or b == "free":
                return a
            return a + (b - a) * (depth - left) / (right - left)
    return curve[-1][1]


def _stable_parent(model, root, simulated):
    # A card can branch off a rotating main lock, possibly via fixed spacer
    # bones. Its angular reference must follow the attachment above that lock.
    candidate = parent = model.bones[root].parent
    seen = set()
    while parent is not None and parent >= 0:
        if parent in seen:
            raise ValueError("发束挂点的骨父级形成循环。")
        seen.add(parent)
        if parent in simulated:
            candidate = model.bones[parent].parent
        parent = model.bones[parent].parent
    if candidate is None or candidate < 0:
        raise ValueError("上段角窗需要一个独立于动态发束的动画父骨。")
    return candidate


def _distance_to_parent(model, bone, ancestor):
    length = 0.
    while bone != ancestor:
        parent = model.bones[bone].parent
        length += math.dist(model.bones[bone].location, model.bones[parent].location)
        bone = parent
    return length


def _guard_angle(maximum, depth, coverage):
    if not coverage or depth > coverage:
        return None
    # Widen the final third of the protected region before letting it go.
    blend = max(0., 3. * depth / coverage - 2.)
    smooth = blend * blend * (3. - 2. * blend)
    return min(180., maximum * (1. + 1.5 * smooth))


def _fit_windows(model, report, options, params):
    maximum, coverage = params["max_angle"], params["guard_depth"]
    if not depth_law._number(coverage) or not 0 <= coverage <= 1:
        raise ValueError("上段角窗的截止深度须在 0 至 1 之间。")
    angle_curve = depth_law.validate_curve(options.get("angle_curve", DEFAULT_ANGLE_CURVE), angle=True)
    return_curve = depth_law.validate_curve(options.get("return_curve", DEFAULT_RETURN_CURVE))
    if params["restore_rate"] and len({gain for _, gain in return_curve}) == 1 and return_curve[0][1] > 0:
        raise ValueError("逐骨长发只接受随深度变化的回正曲线，或将回正率设为零。")
    # Reuse the independently validated fitting of local frames, mount-based
    # positional return, mass distribution and capsule sizes. Set the actual
    # angular limits below with step-to-free semantics.
    opts = dict(options, return_curve=return_curve)
    depth_law._apply(model, report, opts, dict(limit_kind=0, restore_kind=2,
                                               max_angle=maximum, restore_rate=params["restore_rate"]))
    joints = {joint.name: joint for joint in model.joints}
    anchors = {r.bone: i for i, r in enumerate(model.rigids) if r.mode == 0 and not r.collision_group_mask}
    stations = report["stations"]
    simulated = {b for strand in stations for row in strand for b in row["covered_bones"]}
    count, end_count = 0, 0
    initial_bodies = len(model.rigids)
    for strand in stations:
        reference = _stable_parent(model, strand[0]["bone"], simulated)
        arc = _distance_to_parent(model, strand[0]["bone"], reference)
        path = [b for row in strand for b in row["covered_bones"]]
        points = _ends(model, path)
        start = 0
        for row in strand:
            stop = start + len(row["covered_bones"])
            arc += sum(math.dist(points[i], points[i+1]) for i in range(start, stop))
            tip = points[stop]
            start = stop
            body = model.rigids[row["rigid"]]
            prefix, label = body.name.rsplit(":", 1)
            joint = joints[prefix + ":J" + label]
            depth = row["constraint_depth"]
            gain = _swing_gain(angle_curve, depth)
            degrees = 180. if gain == "free" else maximum * gain
            lo, hi = (1., -1.) if degrees >= 180. else (-math.radians(degrees), math.radians(degrees))
            joint.minimum_rotation = (lo, joint.minimum_rotation[1], lo)
            joint.maximum_rotation = (hi, joint.maximum_rotation[1], hi)
            guard = _guard_angle(maximum, depth, coverage)
            row.update(swing_degrees=degrees, swing_free=lo > hi, guard_degrees=None, end_window_radius=None)
            if lo > hi or guard is None or guard >= 180.:
                continue
            if reference not in anchors:
                anchors[reference] = len(model.rigids)
                model.rigids.append(_body(prefix + f":GuardMount{reference}", reference, model.bones[reference].location,
                                          (.05, 0., 0.), 0, 0, 0))
            mount = anchors[reference]
            # Bound the movement of the physical far end as a point. Straight
            # angular windows alone allow the long chain to drift under load.
            # Measure reach on the actual skeleton, including any proximal
            # parent branch. Keep the dead zone proportional to the available
            # chord length; widen it smoothly over the last 30% of coverage.
            fade = max(0., (depth / coverage - .7) / .3)
            width = .7 * math.sin(.5 * math.radians(maximum)) * arc * (1. + 3. * fade**2 * (3. - 2.*fade))
            end_window = _joint(prefix + ":EndWindow" + label, mount, row["rigid"], tip, width, 0., 0., 0.)
            end_window.minimum_rotation, end_window.maximum_rotation = (1., 1., 1.), (-1., -1., -1.)
            model.joints.append(end_window)
            row.update(end_window_radius=width, guard_mount=mount)
            end_count += 1
            # The first local joint on an unbranched mount already imposes an
            # equal or narrower limit in the exact same frame.
            if joint.src_rigid == mount and degrees <= guard:
                continue
            guide = _joint(prefix + ":Guard" + label, mount, row["rigid"], body.location, 0., guard, 0., 0.)
            guide.rotation = joint.rotation
            guide.minimum_location, guide.maximum_location = (1., 1., 1.), (-1., -1., -1.)
            radians = math.radians(guard)
            guide.minimum_rotation, guide.maximum_rotation = (-radians, 1., -radians), (radians, -1., radians)
            model.joints.append(guide)
            row.update(guard_degrees=guard, guard_mount=mount)
            count += 1
    report["new_rigids"] += len(model.rigids) - initial_bodies
    report["new_joints"] += count + end_count
    report.update(topology="authored_swing_windows", guard_depth=coverage, guard_joints=count,
                  end_windows=end_count, limit_kind=2)


def build_model(source, out, chains, options, params, *, preview=False):
    dest = Path(out).resolve()
    if dest == Path(source).resolve() or dest.exists():
        raise FileExistsError(f"请指定新的输出 PMX 路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # The sparse station selector caps at the actual path count. With the cap
    # omitted, even an unweighted intermediate transform gets its own body.
    opts = dict(options, lift_support=False)
    if opts.get("main_segments") is None:
        opts["main_segments"] = max(len(chain) for chain in chains)
    if opts.get("card_segments") is None:
        opts["card_segments"] = len(load_pmx(source).bones)
    with TemporaryDirectory(prefix=".hair-authored-", dir=dest.parent) as directory:
        seed = Path(directory) / "seed.pmx"
        report = sparse.build_model(source, seed, chains, opts, options["base_params"], preview=preview)
        model = load_pmx(seed)
        if report["repaired_trim_chains"]:
            card_balance._isolate_cards(model, report)
        _fit_windows(model, report, opts, params)
        if report["texture_directory"]:
            model.textures = load_pmx(source).textures
        report.update(_write(model, dest, source))
    return report
