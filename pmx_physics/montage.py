"""Produce synchronized, labeled candidate grids and stills for a selection round."""
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from .media import HEIGHT, VIDEO_FPS, WIDTH, ffmpeg_path as _ffmpeg


GAP = 8
PAD = 12
HEADER = 64
CAPTION = 34
PROFILE_CAPTION = 66
PROFILE_COLUMNS = (("硬度", "stiffness"), ("阻尼", "damping"), ("质量倍率", "mass"))
PROFILE_KEYS = {f"{key}_{end}" for _, key in PROFILE_COLUMNS for end in ("root", "tip")}


def _font(size, bold=False):
    system = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    names = [
        os.environ.get("PMX_PHYSICS_FONT"), system / ("msyhbd.ttc" if bold else "msyh.ttc"),
        system / "simhei.ttf", "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    for name in names:
        if name and Path(name).is_file():
            return ImageFont.truetype(str(name), size)
    raise RuntimeError("没有找到中文字体。请设置 PMX_PHYSICS_FONT 指向可用的 TTF 或 TTC。")


def _fit_label(pen, value, font, width):
    text = " ".join(str(value).splitlines())
    if pen.textlength(text, font=font) <= width:
        return text
    while text and pen.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def _frame(folder, cells, size, round_number, label):
    profiled = any(PROFILE_KEYS.issubset(cell["params"]) for cell in cells)
    caption_height = PROFILE_CAPTION if profiled else CAPTION
    width = PAD*2 + size*WIDTH + (size-1)*GAP
    height = HEADER + size*(caption_height+HEIGHT) + (size-1)*GAP + PAD
    image = Image.new("RGBA", (width,height), "#e7ede6")
    pen = ImageDraw.Draw(image)
    pen.rectangle((0,0,width,HEADER-8), fill="#243329")
    heading, caption, numeric = _font(24,True), _font(18), _font(19,True)
    key_font, value_font = _font(16), _font(18, True)
    round_label = "复核 · B2 为上轮所选" if round_number == 3 else f"第 {round_number} 轮"
    pen.text((PAD,11),round_label,font=heading,fill="#d4eca2")
    prefix = PAD + int(pen.textlength(round_label, font=heading)) + 32
    text = _fit_label(pen, label, heading, width-prefix-PAD)
    pen.text((prefix,11),text,font=heading,fill="white")
    if cells[0].get("legend"):
        pen.text((width-PAD, 14), cells[0]["legend"], font=caption, fill="white", anchor="rt")
    slots=[]
    for i,cell in enumerate(cells):
        row,col=divmod(i,size)
        left=PAD+col*(WIDTH+GAP)
        top=HEADER+row*(caption_height+HEIGHT+GAP)
        label=f"{chr(65+row)}{col+1}"
        params=cell["params"]
        pen.rectangle((left,top,left+WIDTH-1,top+caption_height-1), fill="#f6f8f3")
        if PROFILE_KEYS.issubset(params):
            pen.rounded_rectangle((left+4, top+2, left+47, top+23), radius=4, fill="#385840")
            pen.text((left+26, top+12), label, font=numeric, fill="white", anchor="mm")
            step = (WIDTH-52) // len(PROFILE_COLUMNS)
            for column, (name, key) in enumerate(PROFILE_COLUMNS):
                x = left+52+column*step+step//2
                pen.text((x, top+12), name, font=key_font, fill="#526358", anchor="mm")
                for line, end in enumerate(("root", "tip")):
                    value = str(params[f"{key}_{end}"]) + ("×" if key == "mass" else "")
                    extent = pen.textlength(value, font=value_font)
                    face = value_font if extent <= step-6 else _font(max(1, int(value_font.size*(step-6)/extent)), True)
                    pen.text((x, top+35+line*21), value, font=face, fill="#223e2c", anchor="mm")
            for line, end in enumerate(("根", "梢")):
                pen.text((left+26, top+35+line*21), end, font=key_font, fill="#526358", anchor="mm")
        else:
            pen.rounded_rectangle((left+4,top+3,left+47,top+30),radius=4,fill="#385840")
            pen.text((left+25,top+16),label,font=numeric,fill="white",anchor="mm")
            labels = cell.get("axis_labels", params.keys())
            values = cell.get("caption") or "     ".join(f"{key} {number:.2f}" for key, number in zip(labels, params.values()))
            pen.text((left+57,top+4),values,font=caption,fill="#254331")
        y=top+caption_height
        pen.rectangle((left,y,left+WIDTH-1,y+HEIGHT-1),fill=(0,0,0,0))
        slots.append((left,y))
    overlay=folder/"overlay.png"
    image.save(overlay)
    return overlay,width,height,slots


def _call(ffmpeg, args, timeout=180, cwd=None):
    full=[str(Path(ffmpeg).resolve()),"-nostdin","-hide_banner","-v","error","-y",*map(str,args)]
    proc=subprocess.run(full,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,cwd=cwd)
    if proc.returncode:
        detail=proc.stderr.decode("utf8","replace").strip()
        raise RuntimeError(f"FFmpeg 生成对照文件失败。{detail[-1600:]}")
    return proc.stdout.decode("utf8","replace")


def _encode_grid(ffmpeg, source, output, frame):
    overlay,width,height,slots=frame
    n=len(source)
    args=[]
    filters=[]
    for i,path in enumerate(source):
        args.extend(["-threads","1","-i",path])
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,fps={VIDEO_FPS},"
                       f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
                       f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=0xe8ede9,setsar=1[v{i}]")
    args.extend(["-threads","1","-i",overlay])
    layout="|".join(f"{x}_{y}" for x,y in slots)
    inputs="".join(f"[v{i}]" for i in range(n))
    filters.extend([f"{inputs}xstack=inputs={n}:layout={layout}:shortest=1[tiles]",
                    f"[tiles]pad={width}:{height}:0:0:color=black[canvas]",
                    f"[canvas][{n}:v]overlay=format=yuv420[grid]"])
    args.extend(["-filter_complex_threads","2","-filter_complex",";".join(filters),
                 "-map","[grid]","-an","-threads","2","-c:v","libx264","-crf","18",
                 "-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart",
                 "-progress","pipe:1",output])
    info=_call(ffmpeg,args)
    counts=[int(line.partition("=")[2]) for line in info.splitlines() if line.startswith("frame=")]
    if not counts or counts[-1]<1:
        raise ValueError("影片没有可读取的物理预览帧。")
    return counts[-1]


def _stills(ffmpeg, clip, count):
    samples=sorted({round((count-1)*fraction) for fraction in (.25,.55,.82)})
    select="+".join(f"eq(n\\,{i})" for i in samples)
    pattern=clip.parent/(clip.stem+"-still-%02d.jpg")
    _call(ffmpeg,["-i",clip,"-vf","select="+select,"-vsync","0","-threads","1","-q:v","2",pattern])
    result=[]
    for i,frame in enumerate(samples,1):
        generated=clip.parent/(clip.stem+f"-still-{i:02}.jpg")
        dst=clip.parent/(clip.stem+f"-f{frame:04}.jpg")
        generated.replace(dst)
        result.append(dst)
    return result


def make_montages(folder, cells, motions, size, round_number):
    """Write one labeled MP4 per motion, their concatenation and three sample frames per motion.

    Cells cover the full row-major matrix with zero-based integer ids and local media paths
    keyed by motion id. Profiled cells specify six root/tip parameters.
    Legacy cells specify two axes and their labels.
    Returns comparison:Path, motions:{id:Path}, stills:{id:list[Path]}.
    """
    folder=Path(folder).resolve()
    if size not in (2,3,4) or len(cells)!=size*size:
        raise ValueError("对照矩阵需要包含完整的 2×2、3×3 或 4×4 候选。")
    ordered=sorted(cells,key=lambda c:c["id"])
    if [c["id"] for c in ordered]!=list(range(size*size)):
        raise ValueError("候选序号不完整。")
    if not motions or len({m["id"] for m in motions})!=len(motions):
        raise ValueError("需要不同的有效动作。")
    for cell in ordered:
        params = cell["params"]
        if PROFILE_KEYS.intersection(params) and not PROFILE_KEYS.issubset(params):
            raise ValueError("候选需要完整的硬度、阻尼和质量根梢参数。")
        if not all(math.isfinite(value) for value in params.values()):
            raise ValueError("候选参数必须是有限数值。")
        for m in motions:
            path=cell["media"].get(m["id"])
            if not path or not Path(path).is_file():
                raise FileNotFoundError(f"候选 {cell['id']} 的动作预览缺失：{m['id']}")
    ffmpeg=_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("请设置 FFMPEG 或将 ffmpeg 加入 PATH。")
    folder.mkdir(parents=True,exist_ok=True)
    clips, snaps={},{}
    with TemporaryDirectory(dir=folder,prefix=".montage-") as tmp:
        stage=Path(tmp)
        for index,m in enumerate(motions,1):
            mid=m["id"]
            sources=[Path(c["media"][mid]).resolve() for c in ordered]
            clip=stage/f"motion-{index:02}.mp4"
            frame=_frame(stage,ordered,size,round_number,m.get("label") or mid)
            frame_count=_encode_grid(ffmpeg,sources,clip,frame)
            clips[mid]=clip
            snaps[mid]=_stills(ffmpeg,clip,frame_count)
        listing=stage/"clips.txt"
        listing.write_text("".join(f"file '{clip.name}'\n" for clip in clips.values()),encoding="ascii")
        comparison=stage/"comparison.mp4"
        _call(ffmpeg,["-f","concat","-safe","1","-i",listing.name,"-map","0:v:0","-c","copy",
                      "-movflags","+faststart",comparison.name],cwd=stage)
        for p in [*clips.values(),*(s for group in snaps.values() for s in group),comparison]:
            os.replace(p,folder/p.name)
    return {"comparison":folder/"comparison.mp4",
            "motions":{mid:folder/p.name for mid,p in clips.items()},
            "stills":{mid:[folder/p.name for p in paths] for mid,paths in snaps.items()}}
