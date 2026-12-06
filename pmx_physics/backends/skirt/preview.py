"""Local Saba/Bullet skirt simulation and synchronized three-second H.264 previews."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import os
import shutil
import struct
import subprocess

import numpy as np


ROOT = Path(__file__).resolve().parents[3]
MOTION_DIR = Path("D:/Unity_Project/BREAK_URP/Assets/00动画/VMD动画/甜茶")
CLIP_FRAMES = 90  # VMD time runs at 30 fps; output is 60 images at 20 fps.
from ...media import WIDTH, HEIGHT, VIDEO_FPS, ffmpeg_path
PRESETS = {
    "knee": ("高抬膝", "好きish", "motion_L.vmd", 45),
    "turn": ("转髋换向", "はくちゅーむ", "motion_L.vmd", 225),
    "travel": ("横移换重心", "Anyone_But_You", "dance.vmd", 345),
}
TRACK = struct.Struct("<15sI7f64x")
CHANNELS = {"センター", "下半身", "全ての親", "グルーブ", "左足ＩＫ", "右足ＩＫ", "左足", "右足", "左ひざ", "右ひざ",
            "Root", "Hips", "Center", "LeftUpperLeg", "RightUpperLeg"}


def _program(name, variable, candidates):
    configured = os.environ.get(variable)
    if configured:
        path = shutil.which(configured) or configured
        return Path(path) if Path(path).is_file() else None
    return next((Path(p) for p in (*candidates, shutil.which(name)) if p and Path(p).is_file()), None)


def _engine():
    return _program("skirt-preview.exe", "SKIRT_PREVIEW_ENGINE", (ROOT/"dist/skirt-preview.exe",))


def _ffmpeg():
    return ffmpeg_path()


def runtime_check():
    warnings = []
    if not _engine():
        warnings.append("缺少裙面解算器，构建 pmx_physics/backends/skirt/native 或设置 SKIRT_PREVIEW_ENGINE。")
    if not _ffmpeg():
        warnings.append("缺少 FFmpeg，请设置 FFMPEG 或将 ffmpeg 加入 PATH。")
    return {"ready": not warnings, "warning": " ".join(warnings)}


@lru_cache(maxsize=12)
def _resolve_preset(directory, name):
    _, folder, filename, _ = PRESETS[name]
    base = Path(directory)
    if base.is_dir():
        return next((p for p in sorted(base.rglob(filename)) if p.parent.name == folder), None)
    return None


def _preset_source(name):
    return _resolve_preset(os.environ.get("SKIRT_MOTION_DIR", str(MOTION_DIR)), name)


def list_motions():
    result = []
    for key, (label, folder, _, start) in PRESETS.items():
        path = _preset_source(key)
        detail = f"{folder} · {start}–{start+CLIP_FRAMES-1} 帧" if path else "内置骨骼驱动 · 3 秒"
        result.append(dict(id=key, label=label, detail=detail))
    return result


@lru_cache(maxsize=32)
def _find_window(path, size, modified_ns):
    # Parse just the VMD bone chunk. Preserve all Beziers, morph and IK tracks
    # when actually playing the selected interval through the native engine.
    with Path(path).open("rb") as f:
        header = f.read(54)
        if len(header) != 54 or not header.startswith(b"Vocaloid Motion Data 0002"):
            raise ValueError("需要 VMD 0002 模型动作文件。")
        count, = struct.unpack_from("<I", header, 50)
        if not count or count*TRACK.size > size-54 or count > 1_500_000:
            raise ValueError("VMD 缺少有效骨骼或骨关键帧表过大。")
        tracks = defaultdict(list)
        max_frame = 0
        keys = f.read(count*TRACK.size)
    lookup = {name.encode("cp932"): name for name in CHANNELS}
    for name, frame, *values in TRACK.iter_unpack(keys):
        max_frame = max(max_frame, frame)
        channel = lookup.get(name.split(b"\0", 1)[0])
        if channel:
            tracks[channel].append((frame,*values))
    if not max_frame:
        raise ValueError("这份 VMD 只有单帧姿势，请选择包含动作的 VMD。")
    if not tracks or max_frame < CLIP_FRAMES:
        return 0, max_frame
    # Evaluate sparse action windows only around keys, including long or gapped motions.
    points = np.unique([row[0] for t in tracks.values() for row in t])
    last = max(0, min(max_frame-CLIP_FRAMES, int(points[-1])))
    starts = np.unique(np.clip((points//15)*15-30,0,last))
    if len(starts) > 3200:
        starts = starts[np.linspace(0,len(starts)-1,3200,dtype=int)]
    grid = starts[:,None]+np.arange(0, CLIP_FRAMES, 6)[None,:]
    score = np.zeros(len(starts))
    for channel, rows in tracks.items():
        rows = np.array(sorted(rows), dtype=float)
        quats = rows[:,4:].copy()
        # q and -q encode the same rotation. Avoid scoring sign changes as motion.
        if len(rows)>1:
            delta = np.einsum("ij,ij->i", quats[1:], quats[:-1])
            quats[1:] *= np.cumprod(np.where(delta<0, -1.,1.))[:,None]
        travel = np.stack([np.interp(grid,rows[:,0],rows[:,i]) for i in range(1,4)],axis=2)
        turn = np.stack([np.interp(grid,rows[:,0],quats[:,i]) for i in range(4)],axis=2)
        span = np.ptp(travel,axis=1)
        score += np.minimum(20,np.linalg.norm(span,axis=1)) + 3*np.linalg.norm(np.ptp(turn,axis=1),axis=1)
    return int(starts[np.argmax(score)]), max_frame


def _motion_info(path):
    p = Path(path).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() != ".vmd":
        raise ValueError("请选择模型动作 .vmd 文件。")
    info=p.stat()
    start, last=_find_window(str(p),info.st_size,info.st_mtime_ns)
    return p,start,last


def describe_motion(path):
    path,start,end=_motion_info(path)
    return dict(id=str(path),label=path.stem,detail=f"自选 VMD · {start}–{min(end,start+CLIP_FRAMES-1)} 帧")


def _fallback_motion(name, output):
    # Distributable original drives when the user's local dance library is absent.
    keys = []
    for frame,s in ((0,0.),(15,0.),(32,1.),(46,1.),(64,-.75),(77,0.),(90,0.)):
        def add(bone, pos=(0.,0.,0.), axis=(1.,0.,0.), degrees=0.):
            h=math.radians(degrees)*.5
            quat=tuple(math.sin(h)*x for x in axis)+(math.cos(h),)
            keys.append(struct.pack("<15sI7f64s",bone.encode("cp932"),frame,*pos,*quat,bytes(([20]*8+[107]*8)*4)))
        shift={"travel":2.8, "turn":.7, "knee":.4}[name]
        yaw={"travel":16,"turn":55,"knee":9}[name]
        add("センター",(s*shift,-abs(s)*.45,0.),(0.,1.,0.),s*yaw*.35)
        add("下半身",axis=(0.,1.,0.),degrees=s*yaw)
        lift={"travel":.9,"turn":.55,"knee":3.1}[name]
        for side,sign in (("左",1),("右",-1)):
            t=max(sign*s,0)
            add(side+"足ＩＫ",(shift*.65*s,t*lift,-.7*t*lift))
            add(side+"足",degrees=-36*t)
            add(side+"ひざ",degrees=48*t)
    output.write_bytes(struct.pack("<30s20sI",b"Vocaloid Motion Data 0002",b"Skirt drive",len(keys))+b"".join(keys)+bytes(20))


def _run(args, timeout):
    result=subprocess.run([str(x) for x in args],capture_output=True,timeout=timeout,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode:
        log=(result.stderr+result.stdout).decode("utf8","replace")
        raise RuntimeError(f"{Path(args[0]).name} 失败（{result.returncode}）。{log[-800:]}")
    return result.stdout.decode("utf8","replace")


CAMERA_VERSION = 2


def _inputs(model_path, motion_id, options, folder):
    if motion_id in PRESETS:
        path=_preset_source(motion_id)
        start=PRESETS[motion_id][-1] if path else 0
        if not path:
            path=folder/"drive.vmd"
            _fallback_motion(motion_id,path)
    else:
        path,start,_=_motion_info(motion_id)
    start=int(options.get("start_frame",start))
    gravity=float(options.get("gravity",98))
    if not math.isfinite(gravity) or abs(gravity)>1000:
        raise ValueError("重力超出预览范围。")
    def leg(key):
        return -1 if options.get(key) is None else int(options[key])
    return [_engine(),Path(model_path).resolve(),path,folder/"frames.rgb",start,CLIP_FRAMES,gravity,
            int(bool(options.get("show_legs",True))),leg("left_leg"),leg("right_leg")]


def _fields(line):
    return {name:float(value) for name,value in (item.split("=",1) for item in line.split())}


def measure_view(model_path, motion_id, options=None):
    """Projected extents of the actual post-solve skirt and visible leg proxies across every output frame."""
    with TemporaryDirectory(prefix="skirt-camera-") as directory:
        args=_inputs(model_path,motion_id,options or {},Path(directory))
        return _fields(_run([*args,"probe"],120).strip().splitlines()[-1])


def merge_views(samples, previous=None):
    """One camera for all the candidates. Reuse the first round camera whenever its safe area fits."""
    if not samples:
        raise ValueError("相机取景缺少候选轨迹。")
    x0,x1=min(s["low_x"] for s in samples),max(s["high_x"] for s in samples)
    y0,y1=min(s["low_y"] for s in samples),max(s["high_y"] for s in samples)
    if not all(map(math.isfinite,(x0,x1,y0,y1))) or x0>x1 or y0>y1:
        raise ValueError("取景范围无效，请检查裙面是否解算发散。")
    if previous:
        x,y,scale=(previous[k] for k in ("x","y","scale"))
        limit_x=max(x-x0,x1-x,1e-6)
        limit_y=max(y-y0,y1-y,1e-6)
        if limit_x*scale<=WIDTH*.46 and limit_y*scale<=HEIGHT*.46:
            return previous
        # Keep the same principal point when a wider second round needs a smaller scale.
        return dict(x=x,y=y,scale=min(scale,WIDTH*.43/limit_x,HEIGHT*.43/limit_y))
    return dict(x=(x0+x1)/2,y=(y0+y1)/2,scale=min(WIDTH*.86/max(.001,x1-x0),HEIGHT*.86/max(.001,y1-y0)))


def render(model_path, motion_id, output_mp4, options=None):
    """Render the cropped skinned PMX with one fixed scale and camera offset throughout the clip."""
    options = options or {}
    status = runtime_check()
    if not status["ready"]:
        raise RuntimeError(status["warning"])
    target=Path(output_mp4).resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".clip-",dir=target.parent) as folder:
        folder=Path(folder)
        args=_inputs(model_path,motion_id,options,folder)
        path,raw,start=args[2:5]
        camera=options.get("camera") or merge_views([_fields(_run([*args,"probe"],120).strip().splitlines()[-1])])
        log=_run([*args,camera["x"],camera["y"],camera["scale"]],120)
        if raw.stat().st_size != WIDTH*HEIGHT*3*CLIP_FRAMES*VIDEO_FPS//30:
            raise RuntimeError("解算输出的预览帧不完整。")
        staging=folder/"clip.mp4"
        _run([_ffmpeg(),"-hide_banner","-loglevel","error","-y","-f","rawvideo","-pixel_format","rgb24",
              "-video_size",f"{WIDTH}x{HEIGHT}","-framerate",VIDEO_FPS,"-i",raw,"-an","-threads",1,
              "-c:v","libx264","-preset","veryfast","-crf",18,"-pix_fmt","yuv420p","-movflags","+faststart",staging],60)
        os.replace(staging,target)
    summary=log.strip().splitlines()[-1]
    measurements=_fields(summary)
    return dict(frames=CLIP_FRAMES*VIDEO_FPS//30, fps=VIDEO_FPS, source_start=start,
                source=str(path) if path.exists() else "builtin",engine=summary,metrics=measurements,
                camera=camera,camera_version=CAMERA_VERSION)
