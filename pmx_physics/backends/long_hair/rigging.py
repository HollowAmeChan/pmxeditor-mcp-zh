"""Fit articulated PMX long hair while keeping each lock on its original head attachment."""
from collections import defaultdict
import hashlib
import math
import re

import numpy as np

from ..skirt.rigging import (
    ZERO, _body, _ends, _filter_rigids, _joint, _limbs, _proxy_mesh,
    _segment_settings, _selection, _skin, _write, load_pmx, pmx_format,
)

_HAIR = re.compile(r"twin[\s_-]*(?:hair|tail)|pony[\s_-]*tail|pigtail|(?:back|long|rear)[\s_-]*hair|hair[\s_-]*(?:back|long|rear)|ツインテ|ポニテ|ポニーテ|後ろ?髪|長髪|双马尾|双馬尾|馬尾|马尾|后发|後髮|长发|長髮", re.I)
_TRIM = re.compile(r"clip|ornament|ribbon|accessor|飾|饰|リボン|缎带", re.I)
_END = re.compile(r"(?:end|tip|末端|先端)(?:[._ -]?\d+)?$", re.I)


def _family(bone):
    for name in (bone.name, bone.name_e):
        match = _HAIR.search(name)
        if match and not _TRIM.search(name) and not _END.search(name):
            return match.group().lower()
    return None


def _children(model):
    children = defaultdict(list)
    for i, bone in enumerate(model.bones):
        children[bone.parent].append(i)
    return children


def _groups(model):
    children = _children(model)
    family = [_family(b) for b in model.bones]
    named = {i: [j for j in children[i] if family[j] == family[i]]
             for i in range(len(family)) if family[i]}
    weighted = {b for v in model.vertices for b, w in _skin(v.weight) if w > 1e-6}
    simulated = {r.bone for r in model.rigids if r.mode}
    live = weighted | simulated
    families = defaultdict(list)
    for i in named:
        parent = model.bones[i].parent
        if len(named.get(parent, ())) == 1 and family[parent] == family[i]:
            continue
        chain = [i]
        while len(named[chain[-1]]) == 1:
            child = named[chain[-1]][0]
            if child in chain:
                raise ValueError("长发骨骼父子关系形成循环。")
            chain.append(child)
        if len(named[chain[-1]]) > 1:
            # The trunk ending at a branching hair tie supports all locks.
            continue
        # The top attachment on these branching locks carries the ornament rig.
        # Keep that short first section in FK so its head mount stays anchored.
        if re.fullmatch(r"TwinHair_[A-Z]_01_[LR]", model.bones[i].name, re.I) and len(chain) > 3:
            chain = chain[1:]
        if chain and model.bones[chain[0]].parent < 0:
            chain = chain[1:]
        has_skin = any(b in weighted or b in simulated for b in chain)
        if has_skin:
            while chain and chain[-1] not in live:
                chain.pop()
        if len(chain) >= 2 and (has_skin or not model.faces):
            families[family[i]].append(chain)
    result = []
    for family_name, chains in families.items():
        chains.sort(key=lambda c: (model.bones[c[0]].location[0] < 0, model.bones[c[0]].name))
        result.append(dict(name=f"长发 · {family_name} · {len(chains)} 束", chains=chains, closed=False))
    return sorted(result, key=lambda g: -sum(map(len, g["chains"])))


def inspect_model(path):
    model = load_pmx(path)
    groups = _groups(model)
    return dict(name=model.name, groups=groups, legs=_limbs(model),
                bones=[dict(index=i, name=b.name, parent=b.parent) for i, b in enumerate(model.bones)],
                rigids=[dict(index=i, name=r.name, bone=r.bone, mode=r.mode) for i, r in enumerate(model.rigids)],
                diagnostics=[] if groups else ["请用 --chains 指定从根至梢的长发骨链。"])


def _descendants(model, bones):
    children = _children(model)
    result = set(bones)
    stack = list(result)
    while stack:
        for child in children[stack.pop()]:
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


def _trim_paths(model, chains):
    # Some rigs attach their decorative hair cards midway along a main lock,
    # others attach them directly to the fixed tie. Include only named hair trim.
    parents = {b for c in chains for b in c}
    for chain in chains:
        p = model.bones[chain[0]].parent
        while p is not None and p >= 0 and _family(model.bones[p]):
            parents.add(p)
            p = model.bones[p].parent
    children = _children(model)
    def is_trim(i):
        names = (model.bones[i].name, model.bones[i].name_e)
        return any(_HAIR.search(n) and _TRIM.search(n) and not _END.search(n) for n in names)
    paths = []
    for p in sorted(parents):
        for child in children[p]:
            if not is_trim(child):
                continue
            chain = [child]
            while len(kids := [i for i in children[chain[-1]] if is_trim(i)]) == 1:
                if kids[0] in chain:
                    raise ValueError("发饰骨链出现循环。")
                chain.append(kids[0])
            paths.append(chain)
    return paths


def _crop(model, chains, options):
    selected = _selection(model, chains)
    visible = _descendants(model, selected)
    visible.update(b for path in _trim_paths(model, chains) for b in path)
    for chain in chains:
        parent = model.bones[chain[0]].parent
        while parent is not None and parent >= 0 and _family(model.bones[parent]):
            visible.add(parent)
            parent = model.bones[parent].parent
    touched = {i for i, v in enumerate(model.vertices)
               if any(b in visible and w > 1e-6 for b, w in _skin(v.weight))}
    faces = [face for face in model.faces if any(v in touched for v in face)]
    if faces:
        used = sorted({v for f in faces for v in f})
        remap = {v: i for i, v in enumerate(used)}
        model.vertices = [model.vertices[i] for i in used]
        model.faces = [tuple(remap[v] for v in f) for f in faces]
        surface = "mesh"
    else:
        model.vertices, model.faces = [], []
        # An isolated proxy ribbon per root, including the gap between twin tails.
        for chain in chains:
            vertices, faces = _proxy_mesh(model, [chain], False)
            start = len(model.vertices)
            model.vertices.extend(vertices)
            model.faces.extend(tuple(start+i for i in face) for face in faces)
        surface = "proxy"
    material = pmx_format().Material()
    material.name = material.name_e = "Hair"
    material.diffuse, material.ambient = (.57, .58, .83, 1.), (.31, .33, .49)
    material.specular, material.edge_color = ZERO, (.18, .19, .3, 1.)
    material.vertex_count = len(model.faces) * 3
    model.materials, model.textures, model.morphs = [material], [], []
    model.display = pmx_format().Model().display

    # Keep all physics that can reach the cropped vertices via a bone or a
    # joint. A loaded collision mask may add contacts, so keep that world intact.
    deps = {b for v in model.vertices for b,w in _skin(v.weight) if b is not None and b>=0 and w>1e-6}
    stack = list(deps)
    while stack:
        bone = model.bones[stack.pop()]
        parents = [bone.parent]
        if bone.additionalTransform:
            parents.append(bone.additionalTransform[0])
        if bone.isIK:
            parents += [bone.target] + [link.target for link in bone.ik_links]
        for b in parents:
            if b is not None and b >= 0 and b not in deps:
                deps.add(b)
                stack.append(b)
    keep = {i for i,r in enumerate(model.rigids) if r.mode and r.bone in deps}
    neighbours = defaultdict(set)
    for j in model.joints:
        if j.src_rigid is not None and j.dest_rigid is not None:
            neighbours[j.src_rigid].add(j.dest_rigid)
            neighbours[j.dest_rigid].add(j.src_rigid)
    stack = list(keep)
    while stack:
        i = stack.pop()
        for j in neighbours[i] - keep:
            keep.add(j)
            if model.rigids[j].mode:
                stack.append(j)
    if not any(model.rigids[i].mode and model.rigids[i].collision_group_mask for i in keep):
        _filter_rigids(model, sorted(keep))
    return dict(options, _picker_preview_surface=surface, _picker_template=True)


def prepare_preview(source, out, chains, options):
    model = load_pmx(source)
    updated = _crop(model, chains, options)
    _write(model, out, source)
    return updated


def _free_rotation(joint):
    # In Bullet a lower bound above the upper bound means that axis is free.
    joint.minimum_rotation, joint.maximum_rotation = (1.,)*3, (-1.,)*3


def _collapsed_trim(model, paths, tag):
    # Legacy rigs sometimes store an entire physics chain at the hair tie.
    # Rebuild only those collapsed proxies; normal accessory physics stays as authored.
    targets, removed = [], set()
    for path in paths:
        bones = set(path)
        bodies = [(i,r) for i,r in enumerate(model.rigids) if r.mode and r.bone in bones]
        if not bodies:
            continue
        prefixes = {re.sub(r"\d+$","",r.name_e) for _,r in bodies if r.name_e and r.name_e[-1].isdigit()}
        spacers = [(i,r) for i,r in enumerate(model.rigids) if r.bone is None and r.mode
                   and re.sub(r"\d+$","",r.name_e) in prefixes]
        if len(bodies)+len(spacers)<2:
            continue
        points = [r.location for _,r in bodies+spacers]
        span = np.linalg.norm(np.ptp([model.bones[b].location for b in path],axis=0))
        if span<1e-5 or (np.linalg.norm(np.ptp(points,axis=0))>.12*span
                          and not all(r.name_e.startswith(tag) for _,r in bodies)):
            continue
        # Include both ends and cover long unweighted physics gaps. This
        # also handles a whole lock with just one bone-bound legacy rigid.
        driven = {r.bone for _,r in bodies}
        driven.update(path[i] for i in np.linspace(0,len(path)-1,min(5,len(path))).round().astype(int))
        targets.append((path,driven))
        removed.update(i for i,_ in bodies)
        # Omit bone-less leading capsule spacers belonging to this chain only.
        removed.update(i for i,_ in spacers)
    return targets, removed


def _side(name):
    hit = re.search(r"(?:[._ -]|^)([LR])(?:$|[._ -])",name,re.I)
    if hit:
        return hit[1].upper()
    if "左" in name or "left" in name.lower():
        return "L"
    if "右" in name or "right" in name.lower():
        return "R"
    return ""


def _build(model, chains, params):
    selected = _selection(model, chains)
    tag = "LH:" + hashlib.sha256(repr(chains).encode()).hexdigest()[:8] + ":"
    paths = [_ends(model, chain) for chain in chains]
    anchor_bones = [model.bones[c[0]].parent for c in chains]
    if any(b is None or b < 0 for b in anchor_bones):
        raise ValueError("请保留一根固定发根或头骨作为每束长发的父骨。")
    removed = {i for i,r in enumerate(model.rigids) if r.bone in selected or r.name_e.startswith(tag)}
    trims, obsolete = _collapsed_trim(model, _trim_paths(model,chains), tag)
    removed.update(obsolete)
    replaceable = selected | {b for _,driven in trims for b in driven}
    links = []
    for joint in model.joints:
        a,b = joint.src_rigid, joint.dest_rigid
        if a is None or b is None or (a in removed) == (b in removed):
            continue
        inside, outside = (a,b) if a in removed else (b,a)
        old_bone = model.rigids[inside].bone
        # Keep accessory attachments in either joint orientation. Discard
        # the superseded anchoring of the old chain to its kinematic root.
        if old_bone in replaceable and model.rigids[outside].mode:
            links.append((joint, old_bone, outside, a == inside))
    retained = _filter_rigids(model, [i for i in range(len(model.rigids)) if i not in removed])
    previous_count = len(model.rigids)
    previous_joints = len(model.joints)
    bound = {}
    rows, arcs = [], []
    for c, (chain, path, anchor) in enumerate(zip(chains, paths, anchor_bones)):
        lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
        total = float(sum(lengths))
        arc = (np.cumsum(lengths) - .5 * lengths) / total
        _, values = _segment_settings(lengths, params)
        fixed = len(model.rigids)
        model.rigids.append(_body(tag+f"Root{c}", anchor, path[0], (.045*total,0.,0.), 0, 0, 0))
        prev = fixed
        row = []
        # Three head-relative stations resist droop in ordinary MMD gravity;
        # the broader horizontal envelope leaves sideways swing unconstrained.
        stations = {int(np.argmin(abs(arc-t))) for t in (.34,.67,.98)}
        for k, bone in enumerate(chain):
            start, end = path[k:k+2]
            length = lengths[k]
            t = arc[k]
            stiff, drag, scale = (values[name][k] for name in ("stiffness","damping","mass"))
            base = .103 * length * (.32 ** t)
            mass = base * scale
            direction = (end-start)/length
            # PMX Y-aligned capsules use Ry * Rx about local rest axes.
            rot = (math.acos(np.clip(direction[1],-1.,1.)), math.atan2(direction[0],direction[2]), 0.)
            radius = length * .17
            idx = len(model.rigids)
            center = (start+end)*.5
            model.rigids.append(_body(tag+f"Strand{c}.{k}", bone, center,
                                      (radius,length-2*radius,0.),1,0,0,mass,
                                      (.10+.86*drag,.20+.78*drag),2,rot))
            # Angle and restoring torque scale with segment length: splitting a
            # lock into more bones should not multiply its total bending range.
            span = length / total * 8.
            limit = min(75., (4.+40.*(1.-stiff)**1.2)*span)
            spring = .4*base*(total/8.)**2*(1.7+12.*stiff)**2 / max(.25,span)
            j = _joint(tag+f"Joint{c}.{k}", prev, idx, start, 0., limit, 0., spring)
            j.rotation = rot
            j.maximum_rotation = (j.maximum_rotation[0],j.maximum_rotation[1]*.55,j.maximum_rotation[2])
            j.minimum_rotation = tuple(-x for x in j.maximum_rotation)
            model.joints.append(j)
            if k in stations:
                guide = _joint(tag+f"Lift{c}.{k}",fixed,idx,center,0.,0.,0.,0.)
                side = total * (.045 + .40*(1.-stiff)**1.5)
                up = total * (.018 + .033*(1.-stiff))
                guide.maximum_location = (side,up,side)
                guide.minimum_location = tuple(-v for v in guide.maximum_location)
                rate = .103 * total
                guide.spring_constant = (rate*(.9+6.*stiff**2),rate*(22.+32.*stiff),rate*(.9+6.*stiff**2))
                _free_rotation(guide)
                model.joints.append(guide)
            bound[bone] = idx
            row.append(idx)
            prev = idx
        rows.append(row)
        arcs.append(arc)
    # Multiple sheets that share a hair tie should keep their cross section.
    # Link only sibling locks with nearby starts; no joint spans separate tails.
    roots = np.array([p[0] for p in paths])
    totals = [sum(np.linalg.norm(np.diff(p,axis=0),axis=1)) for p in paths]
    forest = list(range(len(chains)))
    def group(i):
        while forest[i] != i:
            i = forest[i]
        return i
    edges = sorted((np.linalg.norm(roots[a]-roots[b]),a,b) for a in range(len(chains)) for b in range(a))
    bands = 0
    for distance,a,b in edges:
        parent_a, parent_b = anchor_bones[a], anchor_bones[b]
        shared = parent_a == parent_b or (model.bones[parent_a].parent == model.bones[parent_b].parent
                                          and model.bones[parent_a].parent >= 0)
        sides = [_side(model.bones[chains[i][0]].name) for i in (a,b)]
        if (not shared or (all(sides) and sides[0]!=sides[1])
                or distance > .085*min(totals[a],totals[b]) or group(a)==group(b)):
            continue
        forest[group(a)] = group(b)
        for t in (.30,.63,.93):
            ia = rows[a][int(np.argmin(abs(arcs[a]-t)))]
            ib = rows[b][int(np.argmin(abs(arcs[b]-t)))]
            pa,pb = (np.array(model.rigids[i].location) for i in (ia,ib))
            size = min(totals[a],totals[b])
            band = _joint(tag+f"Band{a}.{b}.{bands}",ia,ib,(pa+pb)*.5,size*.018,0.,size*.6,0.)
            _free_rotation(band)
            model.joints.append(band)
            bands += 1
    for strip, (path, driven) in enumerate(trims):
        points = _ends(model,path)
        attachment = model.bones[path[0]].parent
        # Preserve a card's authored attachment to a particular main lock.
        # For cards mounted at the tie, choose the nearest whole strand by shape.
        candidates = [c for c,chain in enumerate(chains) if attachment in chain]
        if not candidates:
            spans = [np.linalg.norm(points[:,None,:] - p[None,:,:],axis=2).min(axis=1).mean() for p in paths]
            candidates = [int(np.argmin(spans))]
        c = candidates[0]
        main = np.array([model.rigids[i].location for i in rows[c]])
        for k,bone in enumerate(path):
            if bone not in driven:
                continue
            center = (points[k]+points[k+1])*.5
            length = float(np.linalg.norm(points[k+1]-points[k]))
            stage = int(np.argmin(np.linalg.norm(main-center,axis=1)))
            parent = rows[c][stage]
            # Lightweight followers retain the card weights, FK between samples and
            # a small independent wiggle about the nearest real hair cross section.
            radius = max(length*.16,totals[c]*.002)
            idx = len(model.rigids)
            model.rigids.append(_body(tag+f"Trim{strip}.{k}",bone,center,(radius,0.,0.),1,0,0,
                                      model.rigids[parent].mass*.035,(.82,.89)))
            j = _joint(tag+f"Clip{strip}.{k}",parent,idx,center,totals[c]*.004,
                       5.,12.,.3)
            model.joints.append(j)
            bound[bone] = idx
    for joint,bone,outside,inside_first in links:
        replacement, other = bound[bone], retained[outside]
        joint.src_rigid,joint.dest_rigid = (replacement,other) if inside_first else (other,replacement)
        model.joints.append(joint)

    return dict(columns=len(chains), bones=len(selected), segments=[len(c) for c in chains],
                new_rigids=len(model.rigids)-previous_count, new_joints=len(model.joints)-previous_joints,
                band_joints=bands, repaired_trim_chains=len(trims),
                repaired_trim_rigids=sum(len(d) for _,d in trims),
                reattached_external_joints=len(links), local_gravity_support=True)


def build_model(source, out, chains, options, params, *, preview=False):
    model = load_pmx(source)
    if preview and not options.get("_picker_template"):
        _crop(model, chains, options)
    report = _build(model, chains, params)
    report.update(_write(model, out, source))
    return report


def build_preview(source, out, chains, options, params):
    return build_model(source, out, chains, options, params, preview=True)
