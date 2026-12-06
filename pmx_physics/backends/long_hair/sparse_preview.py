"""Render sparse rigs using the complete authored strand membership."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import preview as hair
from ..skirt import preview as common
from ...media import WIDTH, HEIGHT, VIDEO_FPS, ffmpeg_path

CAMERA_VERSION = 2
merge_views = hair.merge_views
describe_motion = hair.describe_motion
list_motions = hair.list_motions
PRESETS = hair.PRESETS


def _engine():
    name = "long-hair-sparse-preview.exe"
    return common._program(name, "LONG_HAIR_SPARSE_PREVIEW_ENGINE", (common.ROOT / "dist" / name,))


def runtime_check():
    warnings = []
    if not _engine():
        warnings.append("缺少少段长发解算器，请使用 native/build.ps1 -SparseHair 构建。")
    if not ffmpeg_path():
        warnings.append("缺少 FFmpeg，请设置 FFMPEG 或将 ffmpeg 加入 PATH。")
    return dict(ready=not warnings, warning=" ".join(warnings))


def _inputs(model, motion, options, folder):
    chains = options.get("strand_bones")
    if not chains or not all(chains):
        raise ValueError("预览需要原始主发束的完整骨骼索引。")
    (folder / "strand-bones.txt").write_text(
        "".join(" ".join(str(index) for index in strand) + "\n" for strand in chains), encoding="ascii")
    args = common._inputs(model, motion, options, folder)
    args[0] = _engine()
    return args


def measure_view(model_path, motion_id, options=None):
    with TemporaryDirectory(prefix="sparse-hair-view-") as folder:
        return hair._probe(_inputs(model_path, motion_id, options or {}, Path(folder)))


def render(model_path, motion_id, output_mp4, options=None):
    options = options or {}
    status = runtime_check()
    if not status["ready"]:
        raise RuntimeError(status["warning"])
    target = Path(output_mp4).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = common.CLIP_FRAMES * VIDEO_FPS // 30
    with TemporaryDirectory(prefix=".sparse-hair-", dir=target.parent) as directory:
        folder = Path(directory)
        args = _inputs(model_path, motion_id, options, folder)
        source, raw, start = args[2:5]
        camera = options.get("camera") or merge_views([hair._probe(args)])
        log = common._run([*args, camera["x"], camera["y"], camera["scale"]], 120)
        if raw.stat().st_size != WIDTH * HEIGHT * 3 * frames:
            raise RuntimeError("长发解算器输出帧不完整。")
        staging = folder / "video.mp4"
        common._run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                     "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", VIDEO_FPS,
                     "-i", raw, "-an", "-threads", 1, "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", 18, "-pix_fmt", "yuv420p", "-movflags", "+faststart", staging], 90)
        os.replace(staging, target)
    summary = log.strip().splitlines()[-1]
    return dict(frames=frames, fps=VIDEO_FPS, source_start=start, source=str(source),
                metrics=common._fields(summary), engine=summary, camera=camera, camera_version=CAMERA_VERSION)
