"""Fit PMX spring joints to user-selected, ordered columns of a skinned skirt."""
import copy
from collections import defaultdict
from contextlib import ExitStack
from functools import lru_cache
import hashlib
import importlib.util
import math
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile

import numpy as np

ZERO = (0., 0., 0.)


def _preserve_flag_bits(record, read, write, mask):
    """The mmd_tools 2.0 writer omits local-grant and three material draw flags."""
    original_load, original_save = record.load, record.save
    def load(self, stream, *args):
        reader = getattr(stream, read)
        def capture():
            flags = reader()
            self.picker_extra_flags = flags & mask
            return flags
        setattr(stream, read, capture)
        try:
            original_load(self, stream, *args)
        finally:
            setattr(stream, read, reader)
    def save(self, stream):
        writer = getattr(stream, write)
        setattr(stream, write, lambda flags: writer(flags | getattr(self, "picker_extra_flags", 0)))
        try:
            original_save(self, stream)
        finally:
            setattr(stream, write, writer)
    record.load, record.save = load, save


@lru_cache(maxsize=1)
def pmx_format():
    default = Path(os.getenv("APPDATA", ".")) / "Blender Foundation/Blender/4.5/scripts/addons/mmd_tools/core/pmx/__init__.py"
    path = Path(os.environ.get("PMX_FORMAT_MODULE", default))
    if not path.is_file():
        raise ValueError("请安装 Blender mmd_tools，或把 PMX_FORMAT_MODULE 设为 core/pmx/__init__.py 的路径")
    spec = importlib.util.spec_from_file_location("picker_pmx_codec", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _preserve_flag_bits(module.Bone, "readShort", "writeShort", 0x00c0)
    _preserve_flag_bits(module.Material, "readByte", "writeByte", 0xe0)
    module.Joint.load = module.Joint._load
    return module


def load_pmx(path):
    path = Path(path).resolve()
    with path.open("rb") as source:
        prefix = source.read(8)
    if len(prefix) != 8 or prefix[:4] != b"PMX ":
        raise ValueError("文件不是有效的 PMX")
    if struct.unpack("<f", prefix[4:])[0] != 2.0:
        raise ValueError("目前支持 PMX 2.0；包含软体或冲量表情的 PMX 2.1 暂时无法无损导出")
    fmt = pmx_format()
    with fmt.FileReadStream(str(path)) as stream:
        header = fmt.Header()
        header.load(stream)
        stream.setHeader(header)
        model = fmt.Model()
        model.load(stream)
        if stream.readBytes(1):
            raise ValueError("PMX 末尾包含额外数据，当前读写器无法无损导出")
    return model


def _write(model, dest, source):
    dest = Path(dest).resolve()
    if dest == Path(source).resolve() or dest.exists():
        raise FileExistsError(f"请指定新的 PMX 文件，目标已存在或与输入相同：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, suffix=".pmx", delete=False) as stream:
        temporary = Path(stream.name)
    with ExitStack() as rollback:
        rollback.callback(temporary.unlink, missing_ok=True)
        copied = {}
        missing = []
        assets = None
        for i, texture in enumerate(model.textures):
            path = Path(texture.path)
            if not path.is_file():
                missing.append(str(path))
            if path.anchor.lower() == dest.anchor.lower():
                continue
            # An absolute texture name is not portable between PMX readers. Some
            # append it verbatim to the model directory, even on the same computer.
            if assets is None:
                assets = dest.with_name(dest.stem + "_textures")
                try:
                    assets.mkdir()
                except FileExistsError:
                    assets = Path(tempfile.mkdtemp(prefix=dest.stem + "_textures_", dir=dest.parent))
                rollback.callback(assets.rmdir)
            if path not in copied:
                local = assets / f"{i:03d}_{path.name}"
                if path.is_file():
                    rollback.callback(local.unlink, missing_ok=True)
                    shutil.copyfile(path, local)
                copied[path] = local
            texture.path = str(copied[path])
        pmx_format().save(str(temporary), model, add_uv_count=model.header.additional_uvs)
        # Hard-link publication is exclusive and readers only see a complete PMX.
        try:
            os.link(temporary, dest)
        except OSError:
            if os.name != "nt":
                raise
            os.rename(temporary, dest)
        temporary.unlink(missing_ok=True)
        rollback.pop_all()
    return dict(copied_texture_files=len([p for p in copied.values() if p.is_file()]),
                texture_directory=str(assets) if assets is not None else None,
                missing_source_textures=list(dict.fromkeys(missing)))


def _limbs(model):
    choices = [
        ("left", ["左足","左大腿","左太もも","leftupperleg","leftthigh","thighl","upperlegl","lthigh","左腿"]),
        ("right", ["右足","右大腿","右太もも","rightupperleg","rightthigh","thighr","upperlegr","rthigh","右腿"]),
    ]
    by_name = {}
    for i,b in enumerate(model.bones):
        for n in (b.name,b.name_e):
            by_name.setdefault(re.sub(r"[\W_]","",n).lower(),i)
    return {side: next((by_name[n] for n in names if n in by_name), -1) for side,names in choices}


def _order_ring(model, chains):
    """Prefer real inter-column joints, falling back to polar position for a circular skirt."""
    if len(chains)<2:
        return chains,False
    owner = {b:c for c,chain in enumerate(chains) for b in chain}
    adjacent = [set() for _ in chains]
    for j in model.joints:
        if j.src_rigid is None or j.dest_rigid is None:
            continue
        a = owner.get(model.rigids[j.src_rigid].bone)
        b = owner.get(model.rigids[j.dest_rigid].bone)
        if a is not None and b is not None and a != b:
            adjacent[a].add(b)
            adjacent[b].add(a)
    if all(1<=len(x)<=2 for x in adjacent):
        ends = [i for i,n in enumerate(adjacent) if len(n)==1]
        i = ends[0] if ends else 0
        order = [i]
        while more := sorted(adjacent[i]-set(order)):
            i=more[0]
            order.append(i)
        if len(order)==len(chains):
            return [chains[x] for x in order],not ends
    pts = np.array([model.bones[c[0]].location for c in chains])[:,[0,2]]
    centered = pts-pts.mean(axis=0)
    angles = np.arctan2(centered[:,0],centered[:,1])
    order = angles.argsort()
    gaps = np.diff(np.r_[angles[order],angles[order[0]]+2*np.pi])
    seam = int(gaps.argmax())
    if gaps[seam] > 1.65 * np.median(gaps):
        return [chains[i] for i in np.roll(order,-seam-1)],False
    return [chains[i] for i in order], len(chains)>2


def _groups(model):
    children = defaultdict(list)
    for i,b in enumerate(model.bones):
        children[b.parent].append(i)
    garment = re.compile(r"スカート|裙|skirt|コート|coat|ドレス|dress|衣摆|裾",re.I)
    terminal = re.compile(r"(?:end|tip|先端|末端)(?:[._ -]?\d+)?$",re.I)
    named_native=any(garment.search(b.name) for b in model.bones)
    weighted={b for v in model.vertices for b,w in _skin(v.weight) if w>1e-6}
    simulated={r.bone for r in model.rigids if r.mode}
    buckets = defaultdict(list)
    for parent, kids in children.items():
        for kid in kids:
            if not children.get(kid):
                continue
            name=model.bones[kid].name
            match=garment.search(name)
            if not match and not named_native:
                match=garment.search(model.bones[kid].name_e)
            chain = [kid]
            while len(children.get(chain[-1],()))==1:
                child = children[chain[-1]][0]
                child_name=model.bones[child].name
                if child in chain or terminal.search(child_name):
                    break
                if named_native and match and not garment.search(child_name):
                    break
                chain.append(child)
            if any(i in weighted or i in simulated for i in chain):
                while len(chain)>1 and chain[-1] not in weighted and chain[-1] not in simulated:
                    chain.pop()
            if len(chain)<2 or (len(kids)<2 and parent>=0):
                continue
            buckets[parent,match.group().lower() if match else ""].append(chain)
    result=[]
    for (parent,key),chains in buckets.items():
        if not key and len(chains)<3:
            continue
        if not key and not all(model.bones[c[-1]].location[1] < model.bones[c[0]].location[1] for c in chains):
            continue
        ordered,closed=_order_ring(model,chains)
        label=model.bones[parent].name if 0<=parent<len(model.bones) else "根"
        result.append(dict(name=f"{key or '纵向骨链'} · {label} · {len(chains)} 列", chains=ordered, closed=closed, identified=bool(key)))
    named=[g for g in result if g["identified"]]
    return sorted(named or result,key=lambda g:-len(g["chains"]))


def inspect_model(path):
    m = load_pmx(path)
    groups = _groups(m)
    return dict(name=m.name,bones=[dict(index=i,name=b.name,parent=b.parent) for i,b in enumerate(m.bones)],
                rigids=[dict(index=i,name=b.name,bone=b.bone,mode=b.mode) for i,b in enumerate(m.rigids)],
                groups=groups,legs=_limbs(m),diagnostics=[] if groups else ["未识别成组裙骨，可手动指定从根到末端的骨链。"])


def _selection(model, chains):
    if not chains or any(not c for c in chains):
        raise ValueError("请选择至少一列裙骨，空列无法计算")
    bones = set()
    for chain in chains:
        for pos,b in enumerate(chain):
            if type(b) is not int or b not in range(len(model.bones)) or b in bones:
                raise ValueError("骨索引越界或重复。每根骨只能属于一列")
            if pos and model.bones[b].parent != chain[pos-1]:
                raise ValueError(f"{model.bones[b].name} 与上一节并非直接父子骨")
            bones.add(b)
    if any(model.bones[c[0]].parent in bones for c in chains):
        raise ValueError("每列根骨的父级应在选定裙链之外")
    return bones


def _skin(weight):
    if weight.type == 0:
        return [(weight.bones[0],1.)]
    if weight.type in (1,3):
        w = weight.weights[0] if weight.type==1 else weight.weights.weight
        return zip(weight.bones,(w,1-w))
    return zip(weight.bones,weight.weights)


def _proxy_mesh(model, chains, closed):
    """A visible reference surface for input containing only an armature."""
    fmt=pmx_format()
    vertices=[]
    faces=[]
    paths=[_ends(model,c) for c in chains]
    rows=max(map(len,paths))
    strips=[]
    for c,(chain,path) in enumerate(zip(chains,paths)):
        chain_idx=[]
        for k in range(rows):
            t=k*(len(chain))/(rows-1)
            i=min(int(t),len(chain)-1)
            pos=path[i]+(t-i)*(path[i+1]-path[i])
            v=fmt.Vertex()
            v.normal=(0.,0.,1.)
            v.weight=fmt.BoneWeight()
            v.weight.bones=[chain[i]]
            if len(chains)>1:
                v.co=pos.tolist()
                chain_idx.append(len(vertices))
                vertices.append(v)
            else:
                w=np.linalg.norm(path[i+1]-path[i])*.12
                for dx in (-w,w):
                    edge=copy.copy(v)
                    edge.co=(pos[0]+dx,pos[1],pos[2])
                    vertices.append(edge)
                if k:
                    j=len(vertices)-4
                    faces.extend([(j,j+1,j+2),(j+1,j+3,j+2)])
        strips.append(chain_idx)
    for a in range(len(chains) if closed and len(chains)>2 else len(chains)-1):
        left,right=strips[a],strips[(a+1)%len(chains)]
        for i in range(rows-1):
            faces.extend([(left[i],left[i+1],right[i]),(right[i],left[i+1],right[i+1])])
    return vertices,faces


def _crop(model, chains, options):
    options=dict(options)
    selected=_selection(model,chains)
    touched={i for i,v in enumerate(model.vertices) if any(b in selected and w>1e-6 for b,w in _skin(v.weight))}
    faces=[f for f in model.faces if any(v in touched for v in f)]
    if faces:
        used=sorted({v for f in faces for v in f})
        remap={old:i for i,old in enumerate(used)}
        model.vertices=[model.vertices[i] for i in used]
        model.faces=[tuple(remap[i] for i in face) for face in faces]
        options["_picker_preview_surface"]="mesh"
    else:
        model.vertices,model.faces=_proxy_mesh(model,chains,options.get("closed",True))
        options["_picker_preview_surface"]="proxy"
    material=pmx_format().Material()
    material.name=material.name_e="Skirt"
    material.diffuse=(.29,.60,.67,1.)
    material.ambient=(.15,.29,.33)
    material.specular=(0.,0.,0.)
    material.edge_color=(.1,.2,.2,1.)
    material.vertex_count=len(model.faces)*3
    model.materials=[material]
    model.textures=[]
    model.morphs=[]
    model.display=pmx_format().Model().display
    # Preserve the same rigid-to-collision-group relationships as export for the fit.
    # Prune after fitting instead of changing the original rigid indices or root anchors.
    return options


def _body(name, bone, pos, size, mode, group, mask, mass=0., damping=(0.,0.), shape=0, rotation=ZERO):
    r=pmx_format().Rigid()
    r.name=r.name_e=name
    r.bone=bone
    r.location=tuple(pos)
    r.size=tuple(size)
    r.rotation=tuple(rotation)
    r.mode,r.type=mode,shape
    r.collision_group_number,r.collision_group_mask=group,mask
    r.mass=mass
    r.velocity_attenuation,r.rotation_attenuation=damping
    r.friction,r.bounce=.45,0.
    return r


def _joint(name,a,b,pos,move,degrees,k_move,k_rot):
    j=pmx_format().Joint()
    j.name=j.name_e=name
    j.src_rigid,j.dest_rigid=a,b
    j.location,j.rotation=tuple(pos),ZERO
    j.maximum_location=(move,)*3
    j.minimum_location=(-move,)*3
    j.maximum_rotation=(math.radians(degrees),)*3
    j.minimum_rotation=(-math.radians(degrees),)*3
    j.spring_constant=(k_move,)*3
    j.spring_rotation_constant=(k_rot,)*3
    return j


def _ends(model, chain):
    points=[np.array(model.bones[i].location,dtype=float) for i in chain]
    bone=model.bones[chain[-1]]
    end=bone.displayConnection
    if isinstance(end,int) and 0<=end<len(model.bones):
        tip=np.array(model.bones[end].location)
    elif not isinstance(end,int) and end is not None:
        tip=points[-1]+np.array(end)
    else:
        tip=points[-1]
    if np.linalg.norm(tip-points[-1])<1e-4:
        children=[b for b in model.bones if b.parent==chain[-1]]
        if children:
            tip=np.array(children[0].location)
        elif len(points)>1:
            tip=points[-1]+points[-1]-points[-2]
    points.append(tip)
    if min(np.linalg.norm(np.diff(points,axis=0),axis=1))<1e-5:
        raise ValueError(f"所选骨链含零长度骨段：{bone.name}。请去掉末端标记骨或设置骨尾")
    return np.array(points)


def _filter_rigids(m, keep):
    mapping={old:i for i,old in enumerate(keep)}
    m.rigids=[m.rigids[i] for i in keep]
    joints=[]
    for j in m.joints:
        if any(i is not None and i not in mapping for i in (j.src_rigid,j.dest_rigid)):
            continue
        j.src_rigid=mapping.get(j.src_rigid)
        j.dest_rigid=mapping.get(j.dest_rigid)
        joints.append(j)
    m.joints=joints
    return mapping


def _leg_ids(model, opts):
    legs=_limbs(model)
    left,right=(opts.get(s+"_leg",legs[s]) for s in ("left","right"))
    if left==right or not all(type(i) is int and 0<=i<len(model.bones) for i in (left,right)):
        raise ValueError("请指定不同的左右大腿骨")
    return left,right


def _generate_legs(m, legs, aspect):
    result=[]
    for i,index in enumerate(legs):
        thigh=m.bones[index]
        start=np.asarray(thigh.location)
        children=[b for b in m.bones if b.parent==index]
        labels=("左ひざ","左膝","leftknee","leftlowerleg") if i==0 else ("右ひざ","右膝","rightknee","rightlowerleg")
        knee=next((b for b in m.bones if b.name.lower() in labels or b.name_e.lower() in labels),None)
        if knee is None and children:
            knee=min(children,key=lambda b:b.location[1])
        end=np.asarray(knee.location) if knee else _ends(m,[index])[-1]
        d=end-start
        length=np.linalg.norm(d)
        if length<1e-5:
            raise ValueError(f"无法计算 {thigh.name} 的长度")
        radius=max(.105*length,min(.16*length,.9*aspect))
        axis=d/length
        rot=(math.asin(np.clip(axis[2],-1,1)),0.,math.atan2(-axis[0],axis[1]))
        # Euler XYZ rotates +Y onto the length axis (capsule is axially symmetric).
        result.append(_body("Leg"+str(i),index,(start+end)*.5,(radius,max(.01*length,length-2*radius),0.),0,0,0,shape=2,rotation=rot))
        result.append(_body("Knee"+str(i),index,end,(radius*1.03,0.,0.),0,0,0))
    return result


def _layers(retained):
    # Saba/Bullet uses a mutual bit test. A group can safely be reused when all
    # retained bodies on it reject the counterpart. Prefer unused group numbers.
    masks=[0]*16
    occupied=set()
    for body in retained:
        g=body.collision_group_number
        if g not in range(16):
            raise ValueError("原模型含不受支持的碰撞组编号")
        masks[g] |= body.collision_group_mask
        occupied.add(g)
    ordered=sorted(range(16),key=lambda x:(x in occupied,-x))
    for cloth in ordered:
        for leg in ordered:
            if cloth!=leg and not(masks[leg] & 1<<cloth or masks[cloth] & 1<<leg):
                return cloth,leg
    raise ValueError("原模型的 16 个碰撞组无法隔离本次裙和腿碰撞，请在 PE 为裙与腿预留两组")


def _segment_settings(lengths, params):
    """Profiles follow arc length between segment midpoints. A one-segment chain takes its root value."""
    lengths=np.asarray(lengths,dtype=float)
    names=("stiffness","damping","mass")
    profiled=any(f"{name}_{end}" in params for name in names for end in ("root","tip"))
    distance=np.cumsum(lengths)-.5*lengths
    u=(distance-distance[0])/(distance[-1]-distance[0]) if len(distance)>1 else np.zeros(1)
    values={}
    for name in names:
        default=params.get(name,1. if name=="mass" else .5)
        root=float(params.get(name+"_root",default))
        tip=float(params.get(name+"_tip",default))
        if not all(math.isfinite(x) and (x>0 if name=="mass" else 0<=x<=1) for x in (root,tip)):
            raise ValueError(f"{name} 需要有限数值；质量倍率须大于零，硬度及阻尼须在 0 到 1 之间")
        values[name]=root*(1.-u)+tip*u
    if not profiled:
        # Previously saved two-axis sessions used an index-based 40% mass taper.
        values["mass"]=1.-.4*np.arange(len(lengths))/max(1,len(lengths)-1)
    return profiled,values


def _fit(m,chains,o,params,preview):
    selected=_selection(m,chains)
    mode=o.get("leg_mode","none")
    if mode not in ("none","existing","generate"):
        raise ValueError("未知的腿部碰撞模式")
    horizontal=o.get("horizontal","full")
    if horizontal not in ("full","knee_dense"):
        raise ValueError("未知的横向约束类型")
    follow=float(o.get("follow",0))
    stiffness=float(params.get("stiffness",.5))
    damping=float(params.get("damping",.5))
    if not all(math.isfinite(x) and 0<=x<=1 for x in (follow,stiffness,damping)):
        raise ValueError("跟腿、硬度和阻尼必须在 0 到 1 之间")
    legs=_leg_ids(m,o) if follow or mode=="generate" else ()
    points=[_ends(m,c) for c in chains]
    steps=[np.linalg.norm(np.diff(p,axis=0),axis=1) for p in points]
    typical=float(np.median(np.concatenate(steps)))
    closed=o.get("closed",True) and len(chains)>2
    pairs=[(c,c+1) for c in range(len(chains)-1)]
    if closed:
        pairs.append((len(chains)-1,0))
    widths=defaultdict(list)
    knee_ys=[bone.location[1] for bone in m.bones if bone.name in ("左ひざ","右ひざ","左膝","右膝")]
    diagonal_count=0
    for a,b in pairs:
        # Mid-column width is more representative than a collapsed waist root.
        dist=np.linalg.norm(points[a][len(points[a])//2]-points[b][len(points[b])//2])
        if dist>1e-5:
            widths[a].append(dist)
            widths[b].append(dist)
    token=hashlib.sha256(",".join(map(str,sorted(selected))).encode()).hexdigest()[:10]
    tag="SP:"+token+":"
    old_count=len(m.rigids)
    proxies=[]
    if mode=="existing":
        indices=o.get("leg_rigids",[])
        if not indices or any(type(i) is not int or i not in range(old_count) for i in indices):
            raise ValueError("请选择现有的腿部碰撞刚体")
        for index in dict.fromkeys(indices):
            source=m.rigids[index]
            if source.mode!=0 or source.bone in selected:
                raise ValueError(f"请选择跟随腿骨的运动学刚体：{source.name}")
            proxies.append(copy.copy(source))
    elif mode=="generate":
        proxies=_generate_legs(m,legs,typical)
    keep=[i for i,r in enumerate(m.rigids) if r.bone not in selected and not r.name_e.startswith(tag)]
    # Accessories hanging from a skirt may have their own independent rigid chains.
    # Reattach their live joints to the replacement body on the same skirt bone.
    external_links=[]
    keep_set=set(keep)
    for joint in m.joints:
        a,b=joint.src_rigid,joint.dest_rigid
        if a is None or b is None or (a in keep_set)==(b in keep_set):
            continue
        external,old=(a,b) if a in keep_set else (b,a)
        if m.rigids[external].mode and m.rigids[old].bone in selected:
            external_links.append((joint,external,m.rigids[old].bone,a==external))
    retained=_filter_rigids(m,keep)
    cloth_group,leg_group=_layers(m.rigids) if proxies else (0,0)
    if preview and not external_links:
        # Keep other physics when the driver, leg collider or a mixed-weight
        # boundary vertex depends on it. Normal kinematic legs need no extra solve.
        deps=set(selected)|set(legs)|{p.bone for p in proxies if p.bone is not None}
        deps.update(i for v in m.vertices for i,w in _skin(v.weight) if i>=0 and w>1e-6)
        stack=list(deps)
        while stack:
            b=m.bones[stack.pop()]
            inputs=[b.parent]
            if b.additionalTransform:
                inputs.append(b.additionalTransform[0])
            if b.isIK:
                inputs.extend([b.target]+[link.target for link in b.ik_links])
            for i in inputs:
                if i is not None and i>=0 and i not in deps:
                    deps.add(i)
                    stack.append(i)
        if not any(body.mode and body.bone in deps for body in m.rigids):
            m.rigids=[]
            m.joints=[]
    before=len(m.rigids)
    for i,p in enumerate(proxies):
        p.name=p.name_e=tag+f"Leg{i}"
        p.collision_group_number,p.collision_group_mask=leg_group,1<<cloth_group
        m.rigids.append(p)
    mids=[]
    bodies=[]
    segment_geometry=[]
    segment_stiffness=[]
    bound={}
    center_bone=None
    if any(m.bones[c[0]].parent<0 for c in chains):
        center_bone=next((i for i,b in enumerate(m.bones) if b.name=="センター" and i not in selected),None)
        if center_bone is None:
            if any(b.name=="センター" for b in m.bones):
                raise ValueError("请只选择裙骨，保留センター作为上级驱动骨")
            center_bone=len(m.bones)
            driver=pmx_format().Bone()
            driver.name,driver.name_e="センター","Center"
            driver.parent=-1
            driver.location=np.mean([p[0] for p in points],axis=0).tolist()
            m.bones.append(driver)
            if m.display:
                m.display[0].data.append((0,center_bone))
    for c,chain in enumerate(chains):
        root=m.bones[chain[0]]
        anchor=root.parent if root.parent>=0 else center_bone
        if follow:
            name=tag+f"Base{chain[0]}"
            idx=next((i for i,b in enumerate(m.bones) if b.name_e==name),None)
            if idx is None:
                idx=len(m.bones)
                m.bones.append(pmx_format().Bone())
            helper=m.bones[idx]
            helper.name=helper.name_e=name
            helper.parent=anchor
            helper.location=tuple(points[c][0])
            helper.visible=helper.isControllable=helper.isMovable=False
            helper.hasAdditionalRotate=bool(follow)
            helper.additionalTransform=None
            if follow:
                leg=min(legs,key=lambda i:np.linalg.norm(np.asarray(m.bones[i].location)[[0,2]]-points[c][0][[0,2]]))
                helper.additionalTransform=(leg,follow)
                helper.transform_order=max(root.transform_order,m.bones[leg].transform_order)+1
            anchor=idx
        anchor_rigid=len(m.rigids)
        prev=anchor_rigid
        m.rigids.append(_body(tag+f"Anchor{c}",anchor,points[c][0],(.05*typical,0.,0.),0,0,0))
        chain_ids=[]
        chain_mids=[]
        normalized_mass=[]
        profiled,settings=_segment_settings(steps[c],params)
        arc_ends=np.cumsum(steps[c])
        width=float(np.median(widths[c])) if widths[c] else typical
        for j,bone_index in enumerate(chain):
            top,bottom=points[c][j:j+2]
            center=(top+bottom)*.5
            length=steps[c][j]
            radius=min(length*.53,max(length*.28,width*.39))
            geometry_mass=.070*length*width
            mass=geometry_mass*settings["mass"][j]
            stiffness=settings["stiffness"][j]
            damping=settings["damping"][j]
            if profiled:
                # Stiffness stays independent of the user's mass multiplier; it affects
                # both the free angular travel and the spring restoring the rest pose.
                solver_mass=geometry_mass
                drag=(.08+.90*damping,.12+.87*damping)
                angle=2.5+49.5*(1.-stiffness)**1.35
                # Sphere inertia times target angular frequency squared. Using the
                # geometric baseline keeps heavier user choices measurably slower.
                angular_spring=.4*geometry_mass*radius**2*(2.+15.*stiffness)**2
            else:
                solver_mass=mass
                drag=(.22+.72*damping,.38+.60*damping)
                angle=36.-25.*stiffness
                angular_spring=solver_mass*length*length/.07*(1.5+16.*stiffness)
            idx=len(m.rigids)
            m.rigids.append(_body(tag+f"Skirt{c}.{j}",bone_index,center,(radius,0.,0.),1,cloth_group,
                                  1<<leg_group if proxies else 0,mass,drag))
            m.joints.append(_joint(tag+f"V{c}.{j}",prev,idx,top,0.,angle,0.,angular_spring))
            if profiled:
                # A lining supports the rest silhouette against rapid hip turns.
                # Free angular axes leave bending and twisting to the chain joints.
                travel_ratio=.012+1.9*(1.-stiffness)**2
                # Leave contact clearance so a leg and a stiff lining can settle in the same pose.
                if proxies:
                    travel_ratio=max(.095,travel_ratio)
                travel=arc_ends[j]*travel_ratio
                support=_joint(tag+f"Support{c}.{j}",anchor_rigid,idx,bottom,travel,179.9,
                               geometry_mass*(12.*stiffness**2)**2,0.)
                m.joints.append(support)
            prev=idx
            bound[bone_index]=idx
            chain_ids.append(idx)
            chain_mids.append(center)
            normalized_mass.append(solver_mass)
        bodies.append(chain_ids)
        mids.append(chain_mids)
        segment_geometry.append(normalized_mass)
        segment_stiffness.append(settings["stiffness"])
    for a,b in pairs:
        count=max(len(bodies[a]),len(bodies[b]))
        for j in range(count):
            ia=min(int((j+.5)*len(bodies[a])/count),len(bodies[a])-1)
            ib=min(int((j+.5)*len(bodies[b])/count),len(bodies[b])-1)
            pa,pb=mids[a][ia],mids[b][ib]
            span=float(np.linalg.norm(pb-pa))
            ids=bodies[a][ia],bodies[b][ib]
            scale=(segment_geometry[a][ia]+segment_geometry[b][ib])/.14
            stiffness=.5*(segment_stiffness[a][ia]+segment_stiffness[b][ib])
            if profiled:
                lateral=span*(.018+.175*(1.-stiffness)**1.3)
                angle=4.+41.*(1.-stiffness)
                spring=scale*(1.+22.*stiffness**2)
                twist=scale*(.02+.34*stiffness**2)*typical**2
            else:
                lateral=span*(.12-.09*stiffness)
                angle=31.-20*stiffness
                spring=scale*(3.+15.*stiffness)
                twist=scale*(.7+4.*stiffness)*typical**2
            m.joints.append(_joint(tag+f"H{a}.{j}",*ids,(pa+pb)*.5,lateral,angle,spring,twist))
        if horizontal=="knee_dense" and min(len(bodies[a]),len(bodies[b]))>=2:
            # Cross-brace two adjacent rows nearest the knee. For very short skirts
            # this selects the hem. Use the distal two thirds when no knees are known.
            height=np.mean(knee_ys) if knee_ys else np.mean([points[c][round(.66*(len(points[c])-1)),1] for c in (a,b)])
            ia,ib=(min(range(len(mids[c])-1),key=lambda j:abs(.5*(mids[c][j][1]+mids[c][j+1][1])-height)) for c in (a,b))
            for side,(i,k) in enumerate(((ia,ib+1),(ia+1,ib))):
                pa,pb=mids[a][i],mids[b][k]
                ids=bodies[a][i],bodies[b][k]
                scale=(segment_geometry[a][i]+segment_geometry[b][k])/.14
                stiffness=.5*(segment_stiffness[a][i]+segment_stiffness[b][k])
                if profiled:
                    slack=.035+.13*(1.-stiffness)
                    angle=7.+37.*(1.-stiffness)
                    spring=scale*(.65+12.*stiffness**2)
                    twist=scale*(.01+.13*stiffness**2)*typical**2
                else:
                    slack=.10-.055*stiffness
                    angle=32.-14*stiffness
                    spring=scale*(2.+8.*stiffness)
                    twist=scale*(.4+2*stiffness)*typical**2
                m.joints.append(_joint(tag+f"X{a}.{side}",*ids,(pa+pb)*.5,np.linalg.norm(pb-pa)*slack,
                                       angle,spring,twist))
                diagonal_count+=1
    for joint,index,bone,external_is_source in external_links:
        external=retained[index]
        joint.src_rigid,joint.dest_rigid=(external,bound[bone]) if external_is_source else (bound[bone],external)
        m.joints.append(joint)
    return dict(columns=len(chains),bones=len(selected),new_rigids=len(m.rigids)-before,
                new_joints=sum(j.name_e.startswith(tag) for j in m.joints),leg_proxies=len(proxies),
                knee_cross_joints=diagonal_count,reattached_external_joints=len(external_links),follow=follow)


def prepare_preview(source, out, chains, options):
    """Crop skin once. Original bone and rigid indices stay valid in this template."""
    model=load_pmx(source)
    updated=_crop(model,chains,options)
    _write(model,out,source)
    updated["_picker_template"]=True
    return updated


def build_model(source,out,chains,options,params,*,preview=False):
    model=load_pmx(source)
    if preview and not options.get("_picker_template"):
        _crop(model,chains,options)
    report=_fit(model,chains,options,params,preview or options.get("_picker_template",False))
    report.update(_write(model,out,source))
    return report


def build_preview(source,out,chains,options,params):
    return build_model(source,out,chains,options,params,preview=True)
