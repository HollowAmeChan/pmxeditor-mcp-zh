"""Articulate an authored hair forest at a smaller number of original bone heads."""
from collections import defaultdict
import hashlib
import math

import numpy as np

from . import rigging as hair
from .bone_depth import bone_head_depths
from ..skirt.rigging import _body, _ends, _filter_rigids, _joint, _selection, _write, load_pmx

inspect_model = hair.inspect_model


def _selected(model, paths):
    selected = set()
    if not paths:
        raise ValueError("请选择一条或多条长发骨链。")
    for path in paths:
        bones = _selection(model, [path])
        if selected.intersection(bones):
            raise ValueError("长发骨链有重复骨，请将共用的主干作为单独一条链。")
        selected.update(bones)
        parent = model.bones[path[0]].parent
        if parent is None or parent < 0:
            raise ValueError("请保留第一节动态骨的固定父骨。")
    return selected


def _crop(model, chains, options):
    selected = _selected(model, chains)
    # The shared crop walks every descendant of each root. Giving it only the
    # independent top-level paths also supports hand-selected branching trees.
    top = [p for p in chains if model.bones[p[0]].parent not in selected]
    updated = hair._crop(model, top, options)
    if len(top) < len(chains) and updated["_picker_preview_surface"] == "proxy":
        extra = [p for p in chains if model.bones[p[0]].parent in selected]
        for p in extra:
            vertices, faces = hair._proxy_mesh(model, [p], False)
            start = len(model.vertices)
            model.vertices.extend(vertices)
            model.faces.extend(tuple(start + i for i in face) for face in faces)
        model.materials[0].vertex_count = 3 * len(model.faces)
    return updated


def prepare_preview(source, out, chains, options):
    model = load_pmx(source)
    updated = _crop(model, chains, options)
    _write(model, out, source)
    return updated


def _stations(points, requested):
    if type(requested) is not int or requested < 1:
        raise ValueError("每束的物理段数必须是正整数。")
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    count = min(requested, len(arc) - 1)
    starts = [0]
    for i in range(1, count):
        first, stop = starts[-1] + 1, len(arc) - (count - i)
        nearest = np.argmin(abs(arc[first:stop] - arc[-1] * i / count))
        starts.append(first + int(nearest))
    return starts


def _profiles(params):
    result = {}
    for name, default in (("mass", 1.), ("damping", .5), ("stiffness", .5)):
        value = params.get(name, default)
        ends = [float(params.get(name + "_" + end, value)) for end in ("root", "tip")]
        if not all(math.isfinite(x) and (x > 0 if name == "mass" else 0 <= x <= 1) for x in ends):
            raise ValueError(f"{name} 超出范围，质量倍率须大于零，阻尼及硬度须在0到1之间。")
        result[name] = ends
    return result


def _replace(model, paths, trims, tag):
    selected = {b for p in paths for b in p}
    _, obsolete = hair._collapsed_trim(model, trims, tag)
    obsolete.update(i for i, r in enumerate(model.rigids) if r.bone in selected or r.name_e.startswith(tag))
    links = []
    for joint in model.joints:
        a, b = joint.src_rigid, joint.dest_rigid
        if a is None or b is None or (a in obsolete) == (b in obsolete):
            continue
        inside, outside = (a, b) if a in obsolete else (b, a)
        bone = model.rigids[inside].bone
        if bone in selected and model.rigids[outside].mode:
            links.append((joint, bone, outside, a == inside))
    kept = _filter_rigids(model, [i for i in range(len(model.rigids)) if i not in obsolete])
    return [(j, b, kept[r], forward) for j, b, r, forward in links]


def _path_order(model, paths):
    owner = {bone: i for i, path in enumerate(paths) for bone in path}
    result, seen = [], set()
    def visit(i, stack):
        if i in stack:
            raise ValueError("长发骨链父子关系形成循环。")
        if i not in seen:
            parent = owner.get(model.bones[paths[i][0]].parent)
            if parent is not None:
                visit(parent, stack | {i})
            seen.add(i)
            result.append(i)
    for i in range(len(paths)):
        visit(i, set())
    return result


def _articulate(model, path, label, tag, parent, options, profiles, depths, bound):
    card = label.startswith("Card")
    points = _ends(model, path)
    requested = options.get("card_segments", 3) if card else options.get("main_segments", 5)
    slots = _stations(points, requested)
    cuts = slots + [len(path)]
    arc_positions = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    total = float(arc_positions[-1])
    rows = []
    for k, (slot, stop) in enumerate(zip(slots, cuts[1:])):
        start, end = points[[slot, stop]]
        length = float(np.linalg.norm(end - start))
        if length < 1e-5:
            raise ValueError(f"{model.bones[path[slot]].name} 的采样刚体长度为零，请调整分段数。")
        direction = (end - start) / length
        rotation = (math.acos(float(np.clip(direction[1], -1., 1.))),
                    math.atan2(direction[0], direction[2]), 0.)
        bone = path[slot]
        depth = depths[bone]
        p = {name: root * (1. - depth) + tip * depth for name, (root, tip) in profiles.items()}
        # Integrate the represented rest arc rather than assigning one mass per
        # original bone. Shortening or subdividing an FK interval adds no mass.
        arc = float(arc_positions[stop] - arc_positions[slot])
        basis = (.045 if card else .24) * arc * (.30 ** depth)
        mass = basis * p["mass"]
        radius = min(.42 * length, total * (.012 if card else .044))
        center = (start + end) * .5
        rigid = len(model.rigids)
        parent_rigid = rows[-1]["rigid"] if rows else parent
        damping, stiffness = p["damping"], p["stiffness"]
        model.rigids.append(_body(tag + label + f".{k}", bone, center, (radius, length - 2*radius, 0.),
                                  2 if k == 0 else 1, 0, 0, mass,
                                  (.055 + .94*damping, .08 + .915*damping), 2, rotation))
        # Angle is per unit arclength, so changing the number of segments does
        # not multiply the allowed overall curvature. Drag and restoring torque
        # are independent of this envelope and of the user's mass multiplier.
        span = arc / total * 4.
        angle = min(46., (3.5 + 52.*(1. - stiffness)**1.25) * span)
        twist = min(14., max(.65, .18*angle))
        spring = basis * length**2 * (1.1 + 11.*stiffness**2)**2 / 3.
        j = _joint(tag + "J" + label + f".{k}", parent_rigid, rigid, start, 0., angle, 0., spring)
        j.rotation = rotation
        j.maximum_rotation = tuple(map(math.radians, (angle, twist, angle)))
        j.minimum_rotation = tuple(-x for x in j.maximum_rotation)
        j.spring_rotation_constant = (spring, .22*spring, spring)
        model.joints.append(j)
        covered = path[slot:stop]
        bound.update((b, rigid) for b in covered)
        rows.append(dict(rigid=rigid, parent_rigid=parent_rigid, bone=bone,
                         covered_bones=covered, depth=depth, mass_raw=mass, mass=mass,
                         stiffness=stiffness, damping=damping, swing_degrees=angle))
    if options.get("lift_support") and not card:
        # Restrain only the local vertical displacement of a body in the
        # upper half; leave the lower half and all horizontal swing free.
        midpoints = (arc_positions[cuts[:-1]] + arc_positions[cuts[1:]]) * .5
        i = int(np.argmin(abs(midpoints - .47*total)))
        r = rows[i]["rigid"]
        guide = _joint(tag + "Lift" + label, parent, r, model.rigids[r].location, 0., 0., 0., 0.)
        slack = .050 * total
        guide.minimum_location, guide.maximum_location = (1., -slack, 1.), (-1., slack, -1.)
        guide.spring_constant = (0., 6.5*total, 0.)
        hair._free_rotation(guide)
        model.joints.append(guide)
    return rows


def _equalize(model, paths, rows):
    by_parent = defaultdict(list)
    fixed_children = defaultdict(set)
    first_dynamic = {}
    dynamic = {row["rigid"] for chain in rows for row in chain}
    for path, chain in zip(paths, rows):
        for row in chain:
            by_parent[row["parent_rigid"]].append(row)
        if chain[0]["parent_rigid"] in dynamic:
            continue
        first_dynamic[path[0]] = chain[0]
        child = path[0]
        # A hair tie may fork into short FK mounts before the physical roots.
        # Retain these forks as well as the direct physical parent groups.
        visited = set()
        while True:
            parent = model.bones[child].parent
            if parent is None or parent < 0 or parent in visited:
                break
            fixed_children[parent].add(child)
            visited.add(child)
            if not hair._family(model.bones[parent]):
                break
            child = parent

    def first_in_branch(b):
        while b not in first_dynamic:
            children = fixed_children.get(b, ())
            if len(children) != 1:
                return []
            b = next(iter(children))
        return [first_dynamic[b]]

    groups = [group for group in by_parent.values() if len(group) > 1]
    for children in fixed_children.values():
        if len(children) > 1:
            direct = [r for child in children for r in first_in_branch(child)]
            if len(direct) > 1:
                groups.append(direct)
    # Overlapping source and reduced-tree forks impose simultaneous equality.
    # Their connected components preserve the total pre-equalization mass.
    neighbors = defaultdict(set)
    records = {}
    for group in groups:
        for row in group:
            r, first = row["rigid"], group[0]["rigid"]
            neighbors[r].add(first)
            neighbors[first].add(r)
            records[r] = row
    result = []
    remaining = set(records)
    while remaining:
        members, stack = set(), [min(remaining)]
        while stack:
            r = stack.pop()
            if r not in members:
                members.add(r)
                stack.extend(neighbors[r] - members)
        remaining -= members
        ids = sorted(members)
        value = sum(records[r]["mass_raw"] for r in ids) / len(ids)
        for r in ids:
            model.rigids[r].mass = records[r]["mass"] = value
        result.append(dict(rigids=ids, bones=[records[r]["bone"] for r in ids], mass=value))
    return result


def build_model(source, out, chains, options, params, *, preview=False):
    model = load_pmx(source)
    if preview and not options.get("_picker_template"):
        _crop(model, chains, options)
    selected = _selected(model, chains)
    trims = [p for p in hair._trim_paths(model, chains) if not selected.intersection(p)]
    paths = list(chains) + trims
    _selected(model, paths)
    depths = bone_head_depths(model, paths, fixed_bones=options.get("depth_pins"))
    tag = "LH:" + hashlib.sha256(repr(chains).encode()).hexdigest()[:8] + ":"
    links = _replace(model, paths, trims, tag)
    old_rigids, old_joints = len(model.rigids), len(model.joints)
    anchors = {r.bone: i for i, r in enumerate(model.rigids) if r.mode}
    profiles = _profiles(params)
    rows, bound = [None] * len(paths), {}
    for i in _path_order(model, paths):
        path = paths[i]
        parent_bone = model.bones[path[0]].parent
        parent = bound.get(parent_bone, anchors.get(parent_bone))
        if parent is None:
            parent = len(model.rigids)
            anchors[parent_bone] = parent
            model.rigids.append(_body(tag + f"Root{i}", parent_bone, model.bones[path[0]].location,
                                      (.06, 0., 0.), 0, 0, 0))
        label = f"Strand{i}" if i < len(chains) else f"Card{i-len(chains)}"
        rows[i] = _articulate(model, path, label, tag, parent, options, profiles, depths, bound)
    siblings = _equalize(model, paths, rows)
    for j, bone, outside, forward in links:
        inside = bound[bone]
        j.src_rigid, j.dest_rigid = (inside, outside) if forward else (outside, inside)
        model.joints.append(j)
    lift = bool(options.get("lift_support"))
    report = dict(columns=len(chains), bones=len(selected), segments=[len(r) for r in rows[:len(chains)]],
                  new_rigids=len(model.rigids)-old_rigids, new_joints=len(model.joints)-old_joints,
                  band_joints=0, repaired_trim_chains=len(trims),
                  repaired_trim_rigids=sum(len(r) for r in rows[len(chains):]),
                  reattached_external_joints=len(links), local_gravity_support=lift,
                  lift_guides=len(chains) if lift else 0, topology="sparse_independent",
                  stations=rows, sibling_mass_groups=siblings)
    report.update(_write(model, out, source))
    return report


def build_preview(source, out, chains, options, params):
    return build_model(source, out, chains, options, params, preview=True)
