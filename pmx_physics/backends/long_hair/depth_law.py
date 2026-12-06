"""Fit independent PMX swing limits and mount-relative recovery over authored hair depth."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import card_balance, rigging as hair, sparse
from .bone_depth import bone_head_depths
from ..skirt.rigging import _body, _joint, _write, load_pmx


DEFAULT_ANGLE_CURVE = ((0., .15), (.4, .28), (.68, .65), (.82, 1.), (.92, "free"), (1., "free"))
DEFAULT_RETURN_CURVE = ((0., 1.), (1., 0.))
prepare_preview = sparse.prepare_preview


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_curve(points, *, angle=False):
    if not isinstance(points, (tuple, list)) or len(points) < 2:
        raise ValueError("深度曲线至少需要两个 [深度, 值] 节点。")
    for i, point in enumerate(points):
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError("每个深度曲线节点应有两个值。")
        depth, value = point
        if not _number(depth) or not 0 <= depth <= 1 or (i and depth <= points[i-1][0]):
            raise ValueError("曲线深度须为 0 至 1 之间严格递增的有限数值。")
        if angle and value == "free":
            continue
        if not _number(value) or not 0 <= value <= 1:
            raise ValueError("曲线系数须在 0 至 1 之间；角度曲线还支持 free。")
    if points[0][0] != 0 or points[-1][0] != 1:
        raise ValueError("曲线必须包括深度 0 和 1。")
    return points


def _sample(points, depth):
    if depth <= points[0][0]:
        return points[0][1]
    for (start, a), (end, b) in zip(points, points[1:]):
        if depth <= end:
            return b if depth == end else a + (b-a) * (depth-start) / (end-start)
    return points[-1][1]


def _edge_tips(model, paths, depths):
    children = hair._children(model)
    tips = []
    for path in paths:
        last = path[-1]
        candidates = [b for b in children[last] if b in depths]
        linked = model.bones[last].displayConnection
        if isinstance(linked, int) and linked in candidates:
            tips.append(linked)
        else:
            terminal = [b for b in candidates if not children[b] and
                        any(hair._END.search(s) for s in (model.bones[b].name, model.bones[b].name_e))]
            tips.append(terminal[0] if len(terminal) == 1 else last)
    return tips


def _apply(model, report, options, params):
    limit = params["limit_kind"]
    restore = params["restore_kind"]
    maximum = params["max_angle"]
    rate = params["restore_rate"]
    ratio = options.get("radius_ratio", .16)
    if any(type(kind) is not int or kind not in (0, 1, 2) for kind in (limit, restore)):
        raise ValueError("限位与回正模式须为 0、1 或 2。")
    if not _number(maximum) or not 0 <= maximum <= 180:
        raise ValueError("最大摆角须在 0 至 180 度之间。")
    if not _number(rate) or rate < 0:
        raise ValueError("回正角频率须为有限非负数，单位为 rad/s。")
    if not _number(ratio) or not 0 < ratio <= .5:
        raise ValueError("胶囊半径与总长之比须大于 0 且不超过 0.5。")
    angles = validate_curve(options.get("angle_curve", DEFAULT_ANGLE_CURVE), angle=True)
    gains = validate_curve(options.get("return_curve", DEFAULT_RETURN_CURVE))
    allowed = [(d, 180. if v == "free" else maximum*v) for d, v in angles]
    stations = report["stations"]
    paths = [[b for row in strand for b in row["covered_bones"]] for strand in stations]
    depths = bone_head_depths(model, paths, fixed_bones=options.get("depth_pins"))
    ends = _edge_tips(model, paths, depths)
    joints = {j.name: j for j in model.joints}
    anchors = {r.bone:i for i,r in enumerate(model.rigids) if r.mode==0 and not r.collision_group_mask}
    before_bodies, before_joints = len(model.rigids), len(model.joints)
    for strand, end in zip(stations, ends):
        parent = model.bones[strand[0]["bone"]].parent
        mount = anchors.get(parent)
        if mount is None:
            mount = anchors[parent] = len(model.rigids)
            mount_name = model.rigids[strand[0]["rigid"]].name + ":Mount"
            model.rigids.append(_body(mount_name, parent, model.bones[parent].location, (.05,0.,0.), 0,0,0))
        for index, row in enumerate(strand):
            body = model.rigids[row["rigid"]]
            prefix, label = body.name.rsplit(":", 1)
            joint = joints[prefix + ":J" + label]
            if index == 0:
                joint.src_rigid = row["parent_rigid"] = mount
            body.mode = 2
            length = body.size[1] + 2 * body.size[0]
            body.size = (ratio*length, (1-2*ratio)*length, 0.)
            # MC2 evaluates at the child head of the constrained edge. The last
            # station can end at an authored, unweighted terminal transform.
            child = strand[index+1]["bone"] if index+1 < len(strand) else end
            depth = depths[child]
            theta = 180. if not limit else _sample(allowed, depth if limit == 2 else 0.)
            lo, hi = (1., -1.) if theta >= 180. else (-math.radians(theta), math.radians(theta))
            joint.minimum_rotation = (lo, joint.minimum_rotation[1], lo)
            joint.maximum_rotation = (hi, joint.maximum_rotation[1], hi)
            joint.spring_rotation_constant = (0., 0., 0.)
            gain = _sample(gains, depth) if restore == 2 else float(restore == 1)
            stiffness = body.mass * rate**2 * gain if gain else 0.
            if not math.isfinite(stiffness) or stiffness > 3.402823466e38:
                raise ValueError("回正弹簧超出 PMX 的数值范围。")
            if stiffness:
                guide = _joint(prefix + ":Rest" + label, mount, row["rigid"], body.location,
                               0., 0., stiffness, 0.)
                guide.minimum_location = guide.minimum_rotation = (1., 1., 1.)
                guide.maximum_location = guide.maximum_rotation = (-1., -1., -1.)
                model.joints.append(guide)
            row.update(edge_end_bone=child, constraint_depth=depth, swing_degrees=theta,
                       swing_free=lo>hi, return_gain=gain, return_stiffness=stiffness)
    guides = len(model.joints) - before_joints
    report["new_rigids"] += len(model.rigids) - before_bodies
    report["new_joints"] += guides
    report.update(rest_guides=guides, radius_ratio=ratio, limit_kind=limit, restore_kind=restore,
                  max_angle=maximum, restore_rate=rate, topology="depth_law_independent")


def build_model(source, out, chains, options, params, *, preview=False):
    """Write a fitted copy; inactive controls exert no swing spring or positional force."""
    dest = Path(out).resolve()
    if dest == Path(source).resolve() or dest.exists():
        raise FileExistsError(f"请指定新的输出 PMX 路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".hair-depth-", dir=dest.parent) as directory:
        seed = Path(directory) / "seed.pmx"
        report = sparse.build_model(source, seed, chains, dict(options, lift_support=False),
                                    options["base_params"], preview=preview)
        model = load_pmx(seed)
        if report["repaired_trim_chains"]:
            card_balance._isolate_cards(model, report)
        _apply(model, report, options, params)
        if report["texture_directory"]:
            model.textures = load_pmx(source).textures
        report.update(_write(model, dest, source))
    return report
