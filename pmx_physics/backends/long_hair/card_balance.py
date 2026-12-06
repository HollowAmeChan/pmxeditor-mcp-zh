"""Tune secondary hair cards against a fixed, independently fitted main rig."""
from collections import defaultdict
from math import isfinite, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import sparse
from ..skirt.rigging import _body, _joint, _write, load_pmx


def _main_masses(report):
    return {row["bone"]: row["mass"] for path in report["stations"][:report["columns"]] for row in path}


def _freeze_masses(model, report, reference):
    by_rigid = {row["rigid"]: row for path in report["stations"] for row in path}
    main = _main_masses(report)
    source = {int(k): float(v) for k, v in reference.items()}
    if source.keys() != main.keys() or not all(isfinite(v) and v > 0 for v in source.values()):
        raise ValueError("参考主束质量与当前主束的骨骼或段数不匹配。")

    def assign(row, mass):
        row["mass"] = model.rigids[row["rigid"]].mass = mass

    for row in by_rigid.values():
        if row["bone"] in source:
            assign(row, source[row["bone"]])
    for group in report["sibling_mass_groups"]:
        values = {float(np.float32(source[b])) for b in group["bones"] if b in source}
        if len(values) > 1:
            raise ValueError("参考主束的分叉质量与当前拓扑冲突。")
        if values:
            group["mass"] = values.pop()
            for rigid in group["rigids"]:
                assign(by_rigid[rigid], group["mass"])


def _pivot_inertia(body):
    # Bullet 2.89 uses the capsule's bounding box to approximate inertia.
    # The fitted X/Z swing axes cross the cap end, L/2 away from the centre.
    radius, cylinder, _ = body.size
    length = cylinder + 2 * radius
    return body.mass * (length * length + radius * radius) / 3.


def _isolate_cards(model, report):
    mains = {row["rigid"] for path in report["stations"][:report["columns"]] for row in path}
    anchors = {r.bone: i for i, r in enumerate(model.rigids) if r.mode == 0 and not r.collision_group_mask}
    joints = {j.name: j for j in model.joints}
    cards = set()
    initial_bodies = len(model.rigids)
    for path in report["stations"][report["columns"]:]:
        first = path[0]
        parent = model.bones[first["bone"]].parent
        prefix, label = model.rigids[first["rigid"]].name.rsplit(":", 1)
        if parent not in anchors:
            anchors[parent] = len(model.rigids)
            model.rigids.append(_body(prefix + ":Mount" + label, parent, model.bones[parent].location,
                                      (.05, 0., 0.), 0, 0, 0))
        mount = anchors[parent]
        joints[prefix + ":J" + label].src_rigid = first["parent_rigid"] = mount
        for row in path:
            cards.add(row["rigid"])
            # A kinematic goal samples the animated pose before this step of
            # physics. Keep each authored head on its final FK parent even when
            # the visual parent is a main lock that physics subsequently turns.
            model.rigids[row["rigid"]].mode = 2

    # sparse.build_model preserves original accessory connections. A dynamic
    # accessory connected to a main lock could otherwise close a feedback loop.
    # Keep independent accessories, detach only edges entering a main component.
    neighbors = defaultdict(set)
    for j in model.joints:
        a, b = j.src_rigid, j.dest_rigid
        if a is None or b is None or a in cards or b in cards:
            continue
        if model.rigids[a].mode and model.rigids[b].mode:
            neighbors[a].add(b)
            neighbors[b].add(a)
    connected = set(mains)
    stack = list(mains)
    while stack:
        other = neighbors[stack.pop()] - connected
        connected.update(other)
        stack.extend(other)
    retained, detached = [], []
    for j in model.joints:
        a, b = j.src_rigid, j.dest_rigid
        if (a in cards and b in connected) or (b in cards and a in connected):
            detached.append(j.name)
        else:
            retained.append(j)
    model.joints = retained
    report["new_rigids"] += len(model.rigids) - initial_bodies
    report["new_joints"] -= len(detached)
    report["detached_feedback_joints"] = detached
    report["card_mount_bodies"] = [p[0]["parent_rigid"] for p in report["stations"][report["columns"]:]]


def _balance_springs(model, report, recovery, mode):
    # Use the actual generated angular joint. Accessories can also have a joint
    # with the same destination body, so destination ID alone is ambiguous.
    joints = {j.name: j for j in model.joints}

    def station(row):
        body = model.rigids[row["rigid"]]
        prefix, label = body.name.rsplit(":", 1)
        return body, joints[prefix + ":J" + label]

    mains = defaultdict(list)
    for path in report["stations"][:report["columns"]]:
        for row in path:
            body, joint = station(row)
            # Combine left/right mirror stations before interpolating the actual
            # k/I profile in the shared, bone-head-distance depth coordinate.
            mains[round(row["depth"], 5)].append(sqrt(joint.spring_rotation_constant[0] / _pivot_inertia(body)))
    depths = sorted(mains)
    rates = [sum(mains[d]) / len(mains[d]) for d in depths]
    for path in report["stations"][report["columns"]:]:
        mount = path[0]["parent_rigid"]
        for row in path:
            body, joint = station(row)
            omega = recovery * float(np.interp(row["depth"], depths, rates))
            inertia = body.mass if mode == "position" else _pivot_inertia(body)
            stiffness = inertia * omega * omega
            if not isfinite(stiffness) or stiffness > np.finfo(np.float32).max:
                raise ValueError("碎发回弹参数超过 PMX 的数值范围。")
            if mode == "position":
                # In rest pose both frames coincide at this segment's centre.
                # As the mount animates, its frame carries that rest point.
                # All six axes are free. Only translation has spring force.
                prefix, label = body.name.rsplit(":", 1)
                guide = _joint(prefix + ":Rest" + label, mount, row["rigid"], body.location,
                               0., 0., stiffness, 0.)
                guide.minimum_location = guide.minimum_rotation = (1., 1., 1.)
                guide.maximum_location = guide.maximum_rotation = (-1., -1., -1.)
                model.joints.append(guide)
                row["target_position_rate"] = omega
            else:
                old = joint.spring_rotation_constant
                joint.spring_rotation_constant = tuple(stiffness * (k/old[0]) for k in old)
                row["target_swing_rate"] = omega


def build_model(source, out, chains, options, params, *, preview=False):
    """Build a PMX copy, leaving main settings and same-fork mass parity intact.

    base_params supplies the previously selected main-hair endpoints.
    reference_main_masses optionally caches the fitted main masses, keyed by
    original bone ID, at the reference card_segments in options.
    """
    count = params["card_segments"]
    recovery = float(params["recovery"])
    mode = options.get("recovery_mode", "position")
    if mode not in ("position", "angular"):
        raise ValueError("碎发回弹模式应为 position 或 angular。")
    if type(count) is not int or count < 1 or not isfinite(recovery) or recovery < 0:
        raise ValueError("碎发段数须为正整数，回弹倍率须为有限的非负数。")
    dest = Path(out).resolve()
    if dest.exists() or dest == Path(source).resolve():
        raise FileExistsError(f"请选择新的输出 PMX 路径：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".card-balance-", dir=dest.parent) as staging:
        folder = Path(staging)
        fitted = folder / "candidate.pmx"
        report = sparse.build_model(source, fitted, chains, dict(options, card_segments=count),
                                    options["base_params"], preview=preview)
        if not report["repaired_trim_chains"]:
            raise ValueError("所选主发束没有识别到可调节的碎发链。")
        reference = options.get("reference_main_masses")
        if reference is None:
            baseline = report
            if count != options.get("card_segments", 3):
                baseline = sparse.build_model(source, folder / "reference.pmx", chains, options,
                                              options["base_params"], preview=preview)
            reference = _main_masses(baseline)
        model = load_pmx(fitted)
        _freeze_masses(model, report, reference)
        _isolate_cards(model, report)
        old_count = len(model.joints)
        if recovery:
            _balance_springs(model, report, recovery, mode)
        report["rest_guides"] = len(model.joints) - old_count
        report["new_joints"] += report["rest_guides"]
        # Cross-volume fitting may have copied textures into our staging folder.
        # Restore their original paths so _write can publish portable references.
        if report["texture_directory"]:
            model.textures = load_pmx(source).textures
        report.update(_write(model, dest, source))
    report.update(card_segments=count, recovery=recovery, recovery_mode=mode)
    return report
