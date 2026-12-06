"""Articulated, mutually noncolliding long locks with independent secondary hair cards."""
import hashlib
import math

import numpy as np

from . import rigging as hair
from ..skirt.rigging import (
    _body, _ends, _filter_rigids, _joint, _segment_settings, _selection, _write, load_pmx, pmx_format,
)

inspect_model = hair.inspect_model
prepare_preview = hair.prepare_preview


def _trim_stations(path, positions, attached):
    # These narrow cards are often 30+ FK bones long. Span their full length
    # with a small articulated chain, keeping attachment points at the exact bone.
    lengths = np.linalg.norm(np.diff(positions, axis=0), axis=1)
    starts = np.r_[0., np.cumsum(lengths[:-1])]
    count = min(8, len(path))
    stations = {int(np.argmin(abs(starts-t))) for t in np.linspace(0., starts[-1], count)}
    stations.update(i for i,bone in enumerate(path) if bone in attached)
    return sorted(stations)


def _articulate(model, tag, chain, positions, sampled, parent_body, params, label, lift):
    indices = sampled + [len(chain)]
    pose = positions[indices]
    lengths = np.linalg.norm(np.diff(pose, axis=0), axis=1)
    if min(lengths) < 1e-5:
        raise ValueError("发束有重复的物理采样位置，请检查根梢骨位。")
    total = float(sum(lengths))
    arc = (np.cumsum(lengths) - .5*lengths) / total
    _, values = _segment_settings(lengths, params)
    secondary = label.startswith("Card")
    bound = {}
    prev = parent_body
    for k, slot in enumerate(sampled):
        bone = chain[slot]
        length = lengths[k]
        start,end = pose[k:k+2]
        direction = (end-start)/length
        rotation = (math.acos(np.clip(direction[1],-1.,1.)), math.atan2(direction[0],direction[2]), 0.)
        stiffness,damping,mass_scale = (values[n][k] for n in ("stiffness","damping","mass"))
        # Tda and Sour both taper mass, keep twist narrow, and retain high drag
        # without locking the principal swing axes. Scale mass with sampled length.
        inertia = (.019 if secondary else .24)*length*(.18**arc[k])
        mass = inertia * mass_scale
        radius = min(.44*length, total*(.012 if secondary else .044))
        center = .5*(start+end)
        rid = len(model.rigids)
        drag = .42+.579*damping
        model.rigids.append(_body(tag+label+f".{k}", bone, center, (radius,length-2*radius,0.),
                                  2 if k==0 else 1, 0, 0, mass, (drag, .55+.449*damping), 2, rotation))
        local_span = length/total*10.
        swing = min(80., (5.5+69.*(1.-stiffness)**1.4)*local_span)
        twist = min(8., max(.7,.13*swing))
        # Proximal stiffness keeps an outward curve legible even when the free
        # tip trails. Spring uses the unit-mass profile; mass remains independently tunable.
        spring = inertia*(total/8.)**2*(2.4+10.*stiffness)**2 / max(.35,local_span)
        j = _joint(tag+"J"+label+f".{k}",prev,rid,start,0.,swing,0.,spring)
        j.rotation = rotation
        j.maximum_rotation = (math.radians(swing), math.radians(twist), math.radians(swing))
        j.minimum_rotation = tuple(-x for x in j.maximum_rotation)
        j.spring_rotation_constant = (spring,.22*spring,spring)
        model.joints.append(j)
        bound[bone] = rid
        prev = rid

    if lift and not secondary:
        # One guide in the local vertical of the mounting bone. For the other
        # two axes Bullet's lower>upper convention leaves translations unlimited.
        k = int(np.argmin(abs(arc-.80)))
        rid = bound[chain[sampled[k]]]
        guide = _joint(tag+"Lift"+label,parent_body,rid,model.rigids[rid].location,0.,0.,0.,0.)
        slack = .035*total
        guide.minimum_location, guide.maximum_location = (1.,-slack,1.), (-1.,slack,-1.)
        guide.spring_constant = (0., 7.5*total, 0.)
        hair._free_rotation(guide)
        model.joints.append(guide)
    return bound


def build_model(source, out, chains, options, params, *, preview=False):
    model = load_pmx(source)
    if preview and not options.get("_picker_template"):
        hair._crop(model, chains, options)
    selected = _selection(model, chains)
    tag = "LH:" + hashlib.sha256(repr(chains).encode()).hexdigest()[:8] + ":"
    trims = hair._trim_paths(model, chains)
    paths = list(chains) + trims
    geometries = [_ends(model,path) for path in paths]
    if any(model.bones[p[0]].parent is None or model.bones[p[0]].parent < 0 for p in paths):
        raise ValueError("请保留骨链根部的固定父骨。")
    replaced = selected | {b for p in trims for b in p}
    _, obsolete = hair._collapsed_trim(model, trims, tag)
    obsolete.update(i for i,r in enumerate(model.rigids) if r.bone in replaced or r.name_e.startswith(tag))
    # Preserve outside dynamic accessory connections. The former joints to
    # kinematic mounting bodies are superseded by each lock's own root.
    links = []
    for j in model.joints:
        a,b = j.src_rigid,j.dest_rigid
        if a is None or b is None or (a in obsolete)==(b in obsolete):
            continue
        inside,external = (a,b) if a in obsolete else (b,a)
        bone = model.rigids[inside].bone
        if bone in replaced and model.rigids[external].mode:
            links.append((j,bone,external,a==inside))
    retained = _filter_rigids(model, [i for i in range(len(model.rigids)) if i not in obsolete])
    old_rigids,old_joints = len(model.rigids),len(model.joints)
    sampled_roots = {model.bones[p[0]].parent for p in paths}
    attached = sampled_roots | {b for _,b,_,_ in links}
    bound = {}
    # A card rooted under a physical main segment reuses that body at the
    # actual authored pivot. Other cards follow their own kinematic root bone.
    anchors = {r.bone:i for i,r in enumerate(model.rigids) if r.mode and r.bone in sampled_roots}
    lift = bool(options.get("lift_support",False))
    trim_count = 0
    for i,(path,positions) in enumerate(zip(paths,geometries)):
        root = model.bones[path[0]].parent
        parent_body = bound.get(root,anchors.get(root))
        if parent_body is None:
            parent_body = len(model.rigids)
            model.rigids.append(_body(tag+f"Root{i}",root,positions[0],(.06,0.,0.),0,0,0))
            anchors[root] = parent_body
        if i<len(chains):
            sampled = list(range(len(path)))
            label = f"Strand{i}"
        else:
            sampled = _trim_stations(path,positions,attached)
            trim_count += len(sampled)
            label = f"Card{i-len(chains)}"
        bound.update(_articulate(model,tag,path,positions,sampled,parent_body,params,label,lift))
    for j,b,external,inside_first in links:
        inside,outside = bound[b],retained[external]
        j.src_rigid,j.dest_rigid = (inside,outside) if inside_first else (outside,inside)
        model.joints.append(j)
    report = dict(columns=len(chains),bones=len(selected),segments=[len(p) for p in chains],
                  new_rigids=len(model.rigids)-old_rigids,new_joints=len(model.joints)-old_joints,
                  band_joints=0,repaired_trim_chains=len(trims),repaired_trim_rigids=trim_count,
                  reattached_external_joints=len(links),local_gravity_support=lift,
                  lift_guides=len(chains) if lift else 0, topology="independent")
    report.update(_write(model,out,source))
    return report


def build_preview(source,out,chains,options,params):
    return build_model(source,out,chains,options,params,preview=True)
