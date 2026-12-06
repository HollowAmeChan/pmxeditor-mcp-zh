"""Skirt fitting profile for the shared PMX physics audition workflow."""
from pathlib import Path
import json
import os
from importlib import import_module
from tempfile import TemporaryDirectory

def __getattr__(name):
    if name in ("preview","rigging","review"):
        return import_module(f"{__name__}.{name}")
    raise AttributeError(name)

LABEL="裙摆"
from .styles import candidates,first_round_pool,select_first_round
SELECTION_HINT="按动作逐格看裙摆、膝部穿插和停步余摆。"

def bone(value,info):
    if value is None:
        return -1
    if isinstance(value,int) or str(value).lstrip("#").isdecimal():
        i=int(str(value).lstrip("#"))
        if 0<=i<len(info["bones"]):
            return i
    matches=[b["index"] for b in info["bones"] if b["name"]==value]
    if len(matches)!=1:
        raise ValueError(f"骨名不存在或对应多根骨，请改用索引：{value}")
    return matches[0]


def selected_chains(args,info):
    if args.chains:
        raw=json.loads(args.chains.read_text(encoding="utf-8-sig"))
        if not isinstance(raw,list) or not raw or not all(isinstance(c,list) and c for c in raw):
            raise ValueError("骨链 JSON 需要二维数组，每列由根到梢，例如 [[12,13],[20,21]]。")
        return [[bone(v,info) for v in chain] for chain in raw],bool(args.closed)
    groups=info["groups"]
    if not groups:
        raise ValueError("未识别到裙骨组，请用 inspect --details 查看骨名，用 --chains 指定。")
    group=args.group if args.group is not None else "0"
    if str(group).isdigit() and 0<=int(group)<len(groups):
        g=groups[int(group)]
    else:
        g=next((g for g in groups if g["name"]==group),None)
        if not g:
            raise ValueError("未找到所选骨链组，请使用 inspect 给出的组号或名称。")
    return g["chains"],g.get("closed",False) if args.closed is None else args.closed


def motion_list(ids):
    from . import preview
    catalog={m["id"]:m for m in preview.list_motions()}
    selected=[]
    for token in ids or list(catalog):
        m=catalog.get(token) or preview.describe_motion(Path(token).expanduser().resolve(strict=True))
        if m["id"] not in [x["id"] for x in selected]:
            selected.append(m)
    if len(selected)<2:
        raise ValueError("多动作比较至少需要两个不同的动作。")
    return selected


def input_files(motions):
    from . import drives,preview,rigging,styles
    files={"fitting":Path(rigging.__file__), "styles":Path(styles.__file__), "preview":Path(preview.__file__),
           "drives":Path(drives.__file__), "solver":preview._engine()}
    for motion in motions:
        key=motion["id"]
        files["motion:"+key]=preview._preset_source(key) if key in preview.PRESETS else Path(key)
    return files


def prepare_motions(template, folder, motions, options):
    """Save the model-scaled VMDs shared by every candidate and by PE replay."""
    from . import drives,preview

    paths={}
    builtin=[m for m in motions if m["id"] in preview.PRESETS]
    if not builtin:
        return {},motions
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        for m in builtin:
            path=folder/(m["label"]+".vmd")
            staging=Path(temp)/path.name
            drives.write_drive(m["id"],staging,template,options.get("left_leg"),options.get("right_leg"))
            if not path.is_file() or path.read_bytes()!=staging.read_bytes():
                os.replace(staging,path)
            paths[m["id"]]=str(path)
    return {"builtin_drives":paths},[dict(m,vmd=paths.get(m["id"],m["id"])) for m in motions]


def fit_options(args,path):
    from . import rigging
    info=rigging.inspect_model(path)
    chains,closed=selected_chains(args,info)
    opts=dict(closed=closed,leg_mode=args.legs,leg_rigids=args.leg_body or [],follow=args.follow,
              left_leg=bone(args.left_leg,info) if args.left_leg is not None else info["legs"]["left"],
              right_leg=bone(args.right_leg,info) if args.right_leg is not None else info["legs"]["right"],
              horizontal=args.horizontal)
    if not 0<=args.follow<=1:
        raise ValueError("--follow 需要介于 0 和 1 之间。")
    if args.legs=="existing" and not opts["leg_rigids"]:
        raise ValueError("--legs existing 需要 --leg-body 指定一个或多个已有刚体索引。")
    return chains,opts
