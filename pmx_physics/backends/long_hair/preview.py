"""Saba/Bullet playback of selected hair surfaces with a neutral animated head marker."""
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ..skirt import preview as common
from ...media import WIDTH, HEIGHT, VIDEO_FPS, ffmpeg_path

CAMERA_VERSION = 1
merge_views = common.merge_views
list_motions = common.list_motions
describe_motion = common.describe_motion
PRESETS = common.PRESETS


def _engine():
    return common._program("long-hair-preview.exe", "LONG_HAIR_PREVIEW_ENGINE",
                           (common.ROOT / "dist/long-hair-preview.exe",))


def runtime_check():
    warnings = []
    if not _engine():
        warnings.append("缺少长发解算器，请使用 native/build.ps1 -LongHair 构建或设置 LONG_HAIR_PREVIEW_ENGINE。")
    if not ffmpeg_path():
        warnings.append("缺少 FFmpeg，请设置 FFMPEG 或将 ffmpeg 加入 PATH。")
    return dict(ready=not warnings, warning=" ".join(warnings))


def _inputs(model, motion, options, folder):
    # Both backends use identical VMDs, time windows, gravity units and output cadence.
    args = common._inputs(model, motion, options, folder)
    args[0] = _engine()
    return args


def _probe(args):
    lines = common._run([*args, "probe"], 120).strip().splitlines()
    samples = [[float(v) for v in line.partition("=")[2].split(",")]
               for line in lines if line.startswith("signature_sample=")]
    if (not samples or len({len(s) for s in samples}) != 1 or not samples[0]
            or len(samples[0]) % 9 or not all(math.isfinite(v) for s in samples for v in s)):
        raise ValueError("长发的根、中、梢蒙皮轨迹无效。")
    return dict(common._fields(lines[-1]), signature=[v for s in samples for v in s])


def measure_view(model_path, motion_id, options=None):
    with TemporaryDirectory(prefix="long-hair-view-") as folder:
        return _probe(_inputs(model_path, motion_id, options or {}, Path(folder)))


def render(model_path, motion_id, output_mp4, options=None):
    options = options or {}
    status = runtime_check()
    if not status["ready"]:
        raise RuntimeError(status["warning"])
    target = Path(output_mp4).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = common.CLIP_FRAMES * VIDEO_FPS // 30
    with TemporaryDirectory(prefix=".long-hair-", dir=target.parent) as directory:
        folder = Path(directory)
        args = _inputs(model_path, motion_id, options, folder)
        source, raw, start = args[2:5]
        camera = options.get("camera") or merge_views([_probe(args)])
        result = common._run([*args, camera["x"], camera["y"], camera["scale"]], 120)
        if raw.stat().st_size != WIDTH * HEIGHT * 3 * frames:
            raise RuntimeError("长发解算器输出帧不完整。")
        staging = folder / "video.mp4"
        common._run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                     "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", VIDEO_FPS,
                     "-i", raw, "-an", "-threads", 1, "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", 18, "-pix_fmt", "yuv420p", "-movflags", "+faststart", staging], 90)
        os.replace(staging, target)
    summary = result.strip().splitlines()[-1]
    return dict(frames=frames, fps=VIDEO_FPS, source_start=start,
                source=str(source) if source.exists() else "builtin", metrics=common._fields(summary),
                engine=summary, camera=camera, camera_version=CAMERA_VERSION)
