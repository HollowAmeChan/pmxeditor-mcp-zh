"""Persistent physics auditions with two fitting rounds and an optional review."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .profiles import profile


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path,obj):
    temp=path.with_name("."+uuid4().hex+".tmp")
    try:
        temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def digest(path):
    checksum=sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def input_versions(backend,motions):
    paths=backend.input_files(motions)
    return {key:digest(path) if path else None for key,path in paths.items()}


def validate_inputs(config,*,export=False):
    backend=profile(config["type"],config.get("layout"))
    if digest(Path(config["source"]))!=config["source_sha256"]:
        raise ValueError("源 PMX 已更新，请重新建立会话。")
    versions=config.get("input_versions",{})
    if export:
        files=backend.input_files(config["motions"])
        keys=getattr(backend,"EXPORT_INPUT_KEYS",("fitting",))
        valid=all(versions.get(key)==digest(files[key]) for key in keys)
    else:
        valid=versions==input_versions(backend,config["motions"])
    if not valid:
        raise ValueError("物理工具版本或预览输入已变化，请用新的 --session 目录重新生成两轮比较。")


@contextmanager
def lock_session(folder):
    folder.mkdir(parents=True,exist_ok=True)
    # Process-scoped advisory lock also releases if an invocation is interrupted.
    with (folder/".picker.lock").open("a+b") as f:
        if f.tell()==0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:
            raise ValueError("另一个选型命令正在写此会话。") from e
        yield


def setup(args,folder):
    path=args.model.resolve(strict=True)
    manifest=folder/"session.json"
    current=read_json(manifest) if manifest.exists() else None
    layout=None
    if args.type=="long_hair":
        previous_layout=current.get("layout","linked") if current else None
        default_depth="authored" if args.guard_depths is not None else "continuous"
        layout=args.strands or previous_layout or ("sparse" if args.lift_support else default_depth)
        # Older depth sessions include their original geometry and fitting fingerprints.
        if layout=="depth" and previous_layout!="depth":
            layout=previous_layout if previous_layout in ("authored","continuous") else default_depth
        if layout=="card_balance":
            raise ValueError("请用 balance-cards 继续此碎发会话，或用 refine 细选。")
        if layout in ("linked","depth","authored","continuous","traditional") and args.lift_support:
            raise ValueError("--lift-support 适用于 sparse 或 independent 逐束装配。")
        if layout not in ("sparse","depth","authored","continuous","traditional") and any(v is not None for v in (args.segments,args.card_segments,args.depth_pins)):
            raise ValueError("指定物理段数或深度挂点时请使用 --strands sparse、depth 或 traditional。")
        if layout not in ("depth","authored","continuous") and any(v is not None for v in
                                   (args.max_angle,args.return_rate,args.radius_ratio,args.angle_curve,args.return_curve)):
            raise ValueError("指定角限、回正曲线或胶囊比例时请使用 --strands depth。")
        if layout!="authored" and args.guard_depths is not None:
            raise ValueError("自定义上部保护范围需要 --strands authored。")
        if layout!="continuous" and args.tip_slacks is not None:
            raise ValueError("自定义梢端活动余量需要整链保护模式 --strands continuous。")
    backend=profile(args.type,layout)
    chains,opts=backend.fit_options(args,path)
    config=dict(version=1,type=args.type,gravity=args.gravity,source=str(path),source_sha256=digest(path),chains=chains,options=opts,
                motions=backend.motion_list(args.motion),grid=args.grid)
    config["input_versions"]=input_versions(backend,config["motions"])
    if layout in ("independent","sparse","depth","authored","continuous","traditional"):
        config["layout"]=layout
    if current is not None:
        if current.get("layout")!=config.get("layout") or any(current.get(k)!=v for k,v in config.items()):
            raise ValueError("这个会话已有其他模型或设置，请指定新的 --session 目录。")
        if (folder/"template.pmx").is_file():
            return current
        config=current
    elif any(x.name!=".picker.lock" and not (x.is_dir() and x.name.startswith(".preparing-")) for x in folder.iterdir()):
        raise ValueError("新会话需要空目录。")
    with TemporaryDirectory(dir=folder,prefix=".preparing-") as stage:
        tmp=Path(stage)/"template.pmx"
        cropped=backend.rigging.prepare_preview(path,tmp,chains,opts)
        if digest(path)!=config["source_sha256"]:
            raise ValueError("裁剪预览时源 PMX 发生了变化，请重试。")
        config["preview_options"]=cropped
        config.setdefault("active",None)
        write_json(manifest,config)
        os.replace(tmp,folder/"template.pmx")
    return config


def get_pick(result, pick):
    cell=next((c for c in result["cells"] if c["title"]==pick.upper()),None)
    if not cell:
        raise ValueError(f"格号 {pick} 不存在，可选 "+", ".join(c["title"] for c in result["cells"]))
    return cell


def public_result(folder, result):
    response=dict(session=str(folder),round=result["round"],grid=result["size"],
                  type=result["type"],gravity=result["gravity"],compared=result["compared"],preview_surface=result["preview_surface"],
                  artifacts=result["artifacts"],cells=result["cells"],selection=result.get("selection"),next=result["next"])
    if "layout" in result:
        response["layout"]=result["layout"]
    if result["round"]==2 and hasattr(profile(result["type"],result.get("layout")),"review"):
        response["optional_review"]=dict(command="review",session=str(folder),pick="<格号>")
    if "reference" in result:
        response["reference"]=result["reference"]
    if "main_reference" in result:
        response["main_reference"]=result["main_reference"]
    return response


def completed_export(folder,cfg):
    path=folder/"applied.json"
    if not path.is_file():
        return None
    receipt=read_json(path)
    active=cfg.get("active")
    key=receipt.get("round_key")
    if not key and active and active.startswith(f"round-2-from-{receipt['first_pick']}-"):
        cells=read_json(folder/active/"round.json")["cells"]
        if any(c["title"]==receipt["pick"] and c["params"]==receipt["params"] for c in cells):
            key=active
    if not active or key!=active:
        return None
    output=Path(receipt["path"])
    return receipt if output.is_file() and digest(output)==receipt["sha256"] else None


def review(folder,cfg,pick,workers):
    validate_inputs(cfg)
    active=cfg.get("active")
    if not active:
        raise ValueError("请先完成第二轮并选择一个格号。")
    current=read_json(folder/active/"round.json")
    if current["round"]==3:
        active=current["reference"]["source_round"]
        current=read_json(folder/active/"round.json")
    if current["round"]!=2:
        raise ValueError("请先完成第二轮，再用该轮格号进行复核。")
    if not hasattr(profile(cfg["type"],cfg.get("layout")),"review"):
        raise ValueError("所选部件类型尚不支持跨范围复核。")
    return run_round(folder,cfg,3,workers,get_pick(current,pick),review_from=active)


def run_round(folder,cfg,size,workers,parent=None,*,review_from=None):
    backend=profile(cfg["type"],cfg.get("layout"))
    preview=backend.preview_for(cfg["options"]) if hasattr(backend,"preview_for") else backend.preview
    rt=preview.runtime_check()
    if not rt["ready"]:
        raise ValueError(rt["warning"])
    stage=1 if parent is None else 2
    key="round-1" if not parent else f"round-2-from-{parent['title']}-{size}x{size}"
    review_version=None
    if review_from:
        stage=3
        branch=review_from.removeprefix("round-2-from-")
        key=f"round-3-from-{branch}-{parent['title']}"
        review_version=digest(Path(backend.review.__file__))
    target=folder/key
    target.mkdir(exist_ok=True)
    receipt=target/"round.json"
    options=dict(cfg["options"],gravity=cfg["gravity"])
    if cfg.get("layout") in ("sparse","card_balance","depth","authored","continuous","traditional"):
        options["strand_bones"]=cfg["chains"]
    motions=cfg["motions"]
    if hasattr(backend,"prepare_motions"):
        extra,motions=backend.prepare_motions(folder/"template.pmx",folder/"drives",motions,options)
        options.update(extra)
    if receipt.exists():
        saved=read_json(receipt)
        media=saved["artifacts"]
        outputs=[media["comparison"],*media["motions"].values(),*(p for frames in media["stills"].values() for p in frames)]
        if (saved.get("camera_version")==preview.CAMERA_VERSION and saved.get("review_version")==review_version
                and all(Path(p).is_file() for p in outputs)):
            cfg["active"]=key
            write_json(folder/"session.json",cfg)
            return public_result(folder,saved)
    prescreen=not parent and hasattr(backend,"first_round_pool")
    previous_key=review_from or "round-1"
    previous_round=read_json(folder/previous_key/"round.json") if parent else None
    if review_from:
        seen=read_json(folder/"round-1"/"round.json")["cells"]+previous_round["cells"]
        if hasattr(backend,"first_round_pool"):
            seen+=backend.first_round_pool(cfg["grid"])
        cells=backend.review.pool(parent,seen)
    elif hasattr(backend,"session_candidates"):
        cells=backend.session_candidates(size,parent,cfg["options"])
    else:
        cells=backend.first_round_pool(size) if prescreen else backend.candidates(size,parent)
    def prepare(cell):
        p=cell["params"]
        parameter_key=json.dumps(p,sort_keys=True,allow_nan=False,separators=(",",":"))
        cache=folder/"candidates"/sha256(parameter_key.encode("utf8")).hexdigest()[:20]
        cache.mkdir(parents=True,exist_ok=True)
        pmx=cache/"candidate.pmx"
        if not pmx.is_file():
            backend.rigging.build_model(folder/"template.pmx",pmx,cfg["chains"],cfg["preview_options"],p)
        views={}
        for i,m in enumerate(cfg["motions"]):
            path=cache/f"view-v{preview.CAMERA_VERSION}-{i}.json"
            if not path.is_file():
                write_json(path,preview.measure_view(pmx,m["id"],options))
            views[m["id"]]=read_json(path)
        return cell,cache,pmx,views

    def solve(prepared):
        cell,cache,pmx,_=prepared
        files={}
        diagnostics={}
        for i,m in enumerate(cfg["motions"]):
            out=cache/f"motion-{i}.mp4"
            stats=cache/f"motion-{i}.json"
            camera=cameras[m["id"]]
            result=read_json(stats) if stats.is_file() else {}
            if not out.is_file() or result.get("camera")!=camera or result.get("camera_version")!=preview.CAMERA_VERSION:
                result=preview.render(pmx,m["id"],out,dict(options,camera=camera))
                write_json(stats,result)
            files[m["id"]]=str(out)
            diagnostics[m["id"]]=result
        return dict(cell,media=files,measurements=diagnostics)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        prepared=list(pool.map(prepare,cells))
        selection=None
        if prescreen or review_from:
            views=[item[3] for item in prepared]
            if review_from:
                indices,selection=backend.review.select(cells,views)
            else:
                indices,selection=backend.select_first_round(size,cells,views)
            selected=[]
            for pos,i in enumerate(indices):
                cell,cache,pmx,views=prepared[i]
                row,col=divmod(pos,size)
                cell=dict(cell,id=pos,title=f"{chr(65+row)}{col+1}",row=row,col=col)
                selected.append((cell,cache,pmx,views))
            prepared=selected
        previous=previous_round.get("cameras",{}) if previous_round else {}
        cameras={m["id"]:preview.merge_views([row[3][m["id"]] for row in prepared],previous.get(m["id"]))
                 for m in cfg["motions"]}
        rendered=list(pool.map(solve,prepared))
    from .montage import make_montages
    media=make_montages(target,rendered,cfg["motions"],size,stage)
    media=json.loads(json.dumps(media,default=str,ensure_ascii=False))
    result=dict(round=stage,size=size,type=cfg["type"],gravity=cfg["gravity"],cameras=cameras,camera_version=preview.CAMERA_VERSION,selection=selection,cells=[{k:v for k,v in c.items() if k!="media"} for c in rendered],
                compared=motions,preview_surface=cfg["preview_options"].get("_picker_preview_surface","mesh"),
                artifacts=media,next={"command":"refine" if stage==1 else "apply","session":str(folder),
                                      "pick":"<格号>","reason":backend.SELECTION_HINT})
    if review_from:
        result["review_version"]=review_version
        result["reference"]=dict(round=2,pick=parent["title"],cell="B2",source_round=review_from)
    if cfg.get("layout"):
        result["layout"]=cfg["layout"]
    if "main_reference" in cfg:
        result["main_reference"]=cfg["main_reference"]
    write_json(receipt,result)
    cfg["active"]=key
    write_json(folder/"session.json",cfg)
    return public_result(folder,result)


def apply(folder,cfg,pick,out):
    if not cfg.get("active"):
        raise ValueError("请先完成细选，再应用所选格号。")
    result=read_json(folder/cfg["active"]/"round.json")
    if result["round"] not in (2,3):
        raise ValueError("请先完成细选，再应用所选格号。")
    choice=get_pick(result,pick)
    src=Path(cfg["source"])
    validate_inputs(cfg,export=True)
    target=(out or src.with_name(src.stem+"_物理选型.pmx")).resolve()
    if target.suffix.lower()!=".pmx" or target==src:
        raise ValueError("目标必须是新 .pmx 文件，原模型和已有文件不能覆盖。")
    if target.exists():
        receipt=completed_export(folder,cfg)
        if receipt and Path(receipt["path"])==target and receipt["pick"]==choice["title"]:
            return receipt
        raise ValueError("目标文件已存在，请使用新的输出路径。")
    report=profile(cfg["type"],cfg.get("layout")).rigging.build_model(src,target,cfg["chains"],cfg["options"],choice["params"])
    source_key=result["reference"]["source_round"] if result["round"]==3 else cfg["active"]
    receipt=dict(session=str(folder),source=str(src),path=str(target),round=result["round"],round_key=cfg["active"],
                 first_pick=source_key.removeprefix("round-2-from-").rsplit("-",1)[0],pick=choice["title"],params=choice["params"],
                 physics=report,sha256=digest(target))
    if result["round"]==3:
        receipt["second_pick"]=result["reference"]["pick"]
    write_json(folder/"applied.json",receipt)
    return receipt
