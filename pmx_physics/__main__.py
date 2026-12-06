"""PMX physics fitting CLI for automated model-editing workflows."""
import argparse
import json
from pathlib import Path
import sys

from .profiles import PROFILES,profile


class CommandParser(argparse.ArgumentParser):
    def error(self,message):
        raise ValueError(message)


def parser(argv):
    ap=CommandParser(prog="pmx-physics",description="AI 驱动的 PMX 部件物理选型。输出 JSON、带格号的同步视频和关键帧图。")
    ap.add_argument("--json",action="store_true",help="输出 JSON（默认）")
    sub=ap.add_subparsers(dest="command",required=True)
    sub.add_parser("types",help="列出可用部件类型")
    def typed(name,help):
        p=sub.add_parser(name,help=help)
        p.add_argument("--type",choices=PROFILES,default="skirt")
        return p
    typed("doctor","检查本地运行环境")
    typed("motions","列出预设动作与来源")
    inspect=typed("inspect","识别 PMX 中的可选骨链与碰撞体")
    inspect.add_argument("model",type=Path)
    inspect.add_argument("--details",action="store_true",help="包括所有骨和刚体索引")
    start=typed("start","生成第一轮多动作比较矩阵")
    start.add_argument("model",type=Path)
    start.add_argument("--session",type=Path,required=True,help="新会话目录，或相同设置的既有会话")
    pick=start.add_mutually_exclusive_group()
    pick.add_argument("--group",help="inspect 的组号或完整组名，默认首组")
    pick.add_argument("--chains",type=Path,help="骨名或索引的二维 JSON 数组，每列从根到梢")
    probe=CommandParser(add_help=False,allow_abbrev=False)
    probe.add_argument("--type",default="skirt")
    selected,_=probe.parse_known_args(argv)
    if selected.type in PROFILES:
        from .profiles import configure_parser
        configure_parser(selected.type,start)
    start.add_argument("--motion",action="append",help="动作 ID 或本地 VMD 路径，可重复，默认全部预设")
    start.add_argument("--gravity",type=float,choices=[0.,98.],default=98.,help="预览世界重力，不写入 PMX")
    balance=sub.add_parser("balance-cards",help="固定所选主发参数，另开会话比较碎发段数和回弹")
    balance.add_argument("session",type=Path,help="已有的逐束稀疏长发会话")
    balance.add_argument("--pick",required=True,help="当前轮中要固定的主发参数格号")
    balance.add_argument("--out-session",type=Path,required=True)
    balance.add_argument("--segments",type=int,help="主发物理段数，默认沿用原会话")
    balance.add_argument("--card-counts",type=int,nargs=3,metavar=("LEFT","MIDDLE","RIGHT"),
                         help="碎发各列的段数上限，默认按最长链取 3/8/15 段")
    balance.add_argument("--recovery-mode",choices=("position","angular"),default="position",
                         help="position 将各段拉回挂点坐标下的原位置，angular 单独比较局部角弹簧")
    balance.add_argument("--recoveries",type=float,nargs=3,metavar=("TOP","MIDDLE","BOTTOM"),
                         help="0 为原弹簧，正数是相对同深度主发的名义回弹频率倍率")
    refine=sub.add_parser("refine",help="围绕第一轮选中的格号生成第二轮")
    refine.add_argument("session",type=Path)
    refine.add_argument("--pick",required=True)
    review=sub.add_parser("review",help="跨范围复核第二轮所选格号",
                          description="复核固定为 3×3。B2 保留第二轮所选格号的参数，八个邻格用于跨范围比较。")
    review.add_argument("session",type=Path)
    review.add_argument("--pick",required=True,help="第二轮选中的格号，例如 C1")
    for p in (start,refine):
        p.add_argument("--grid",type=int,choices=[2,3,4],default=3 if p is start else None)
    for p in (start,refine,review,balance):
        p.add_argument("--workers",type=int,choices=range(1,17),default=5,metavar="1..16")
    show=sub.add_parser("show",help="读取已生成的矩阵、关键帧、指标和下一步")
    show.add_argument("session",type=Path)
    apply=sub.add_parser("apply",help="将第二轮或可选复核轮的物理装配写入完整 PMX 副本")
    apply.add_argument("session",type=Path)
    apply.add_argument("--pick",required=True,help="当前第二轮或复核轮的格号")
    apply.add_argument("--out",type=Path)
    for command in sub.choices.values():
        command.add_argument("--json",action="store_true",help=argparse.SUPPRESS)
    return ap


def execute(args):
    cmd=args.command
    if cmd=="types":
        return dict(types=[dict(id=k,label=v[0],description=v[1]) for k,v in PROFILES.items()])
    if cmd in ("doctor","motions","inspect"):
        backend=profile(args.type)
        if cmd=="doctor":
            default_backend=profile("long_hair","sparse") if args.type=="long_hair" else backend
            runtime=default_backend.preview.runtime_check()
            try:
                backend.rigging.pmx_format()
            except (OSError, ValueError,ImportError) as error:
                runtime.update(ready=False,warning=(runtime["warning"]+" "+str(error)).strip())
            return dict(type=args.type,**runtime)
        if cmd=="motions":
            return dict(motions=backend.preview.list_motions())
        info=backend.rigging.inspect_model(args.model)
        groups=[dict(g,id=i) for i,g in enumerate(info["groups"])]
        result={k:v for k,v in info.items() if k not in ("bones","rigids","groups")}
        result.update(type=args.type,source=str(args.model.resolve()),groups=groups,
                      bone_count=len(info["bones"]),rigid_count=len(info["rigids"]))
        if args.details:
            result.update(bones=info["bones"],rigids=info["rigids"])
        return result
    from . import session
    folder=args.session.resolve()
    if cmd!="start" and not (folder/"session.json").is_file():
        raise ValueError("找不到选型会话。")
    if cmd=="balance-cards":
        from .backends.long_hair import balance_profile
        target=args.out_session.resolve()
        if target==folder:
            raise ValueError("请用 --out-session 指定单独的碎发比较目录。")
        with session.lock_session(target):
            cfg=balance_profile.setup(folder,target,args)
            return session.run_round(target,cfg,3,args.workers)
    if cmd=="show":
        cfg=session.read_json(folder/"session.json")
        if not cfg.get("active"):
            raise ValueError("尚无已完成轮次。")
        result=session.public_result(folder,session.read_json(folder/cfg["active"]/"round.json"))
        receipt=session.completed_export(folder,cfg)
        if receipt:
            result.update(applied=receipt,next=None)
        return result
    with session.lock_session(folder):
        if cmd=="start":
            cfg=session.setup(args,folder)
            return session.run_round(folder,cfg,args.grid,args.workers)
        cfg=session.read_json(folder/"session.json")
        if cmd=="review":
            return session.review(folder,cfg,args.pick,args.workers)
        if cmd=="refine":
            session.validate_inputs(cfg)
            first=session.read_json(folder/"round-1/round.json")
            parent=dict(session.get_pick(first,args.pick),size=first["size"])
            return session.run_round(folder,cfg,args.grid or first["size"],args.workers,parent)
        return session.apply(folder,cfg,args.pick,args.out)


def main(argv=None):
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        argv=sys.argv[1:] if argv is None else argv
        args=parser(argv).parse_args(argv)
        result=execute(args)
        print(json.dumps(dict(ok=True,**result),ensure_ascii=False,allow_nan=False))
        return 1 if result.get("ready") is False else 0
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),kind=type(exc).__name__),ensure_ascii=False))
        return 1


if __name__=="__main__":
    raise SystemExit(main())
