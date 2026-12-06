"""Render the original fine-card surfaces in orange against their main strands."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import preview as hair, sparse_preview
from ..skirt import preview as common
from ...media import WIDTH, HEIGHT, VIDEO_FPS, ffmpeg_path

CAMERA_VERSION = 1
merge_views = common.merge_views


def engine():
    name = "long-hair-cards-preview.exe"
    return common._program(name, "LONG_HAIR_CARDS_PREVIEW_ENGINE", (common.ROOT / "dist" / name,))


def runtime_check():
    if not engine():
        return dict(ready=False, warning="请用 native/build.ps1 -CardBalance 构建碎发预览器。")
    return dict(ready=bool(ffmpeg_path()), warning="" if ffmpeg_path() else "缺少 FFmpeg。")


def _inputs(model, motion, options, folder):
    main = options["strand_bones"]
    selection = dict(options, strand_bones=main + options["card_bones"])
    args = sparse_preview._inputs(model, motion, selection, folder)
    args[0], args[7] = engine(), len(main)
    return args


def measure_view(model_path, motion_id, options):
    with TemporaryDirectory(prefix="hair-cards-view-") as directory:
        return hair._probe(_inputs(model_path, motion_id, options, Path(directory)))


def render(model_path, motion_id, output_mp4, options):
    target = Path(output_mp4)
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = common.CLIP_FRAMES * VIDEO_FPS // 30
    with TemporaryDirectory(prefix=".cards-", dir=target.parent) as directory:
        folder = Path(directory)
        args = _inputs(model_path, motion_id, options, folder)
        motion, raw, start = args[2:5]
        camera = options.get("camera") or merge_views([hair._probe(args)])
        log = common._run([*args, camera["x"], camera["y"], camera["scale"]], 120)
        if raw.stat().st_size != frames * WIDTH * HEIGHT * 3:
            raise RuntimeError("碎发预览输出帧不完整。")
        staging = folder / "clip.mp4"
        common._run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                     "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", VIDEO_FPS,
                     "-i", raw, "-an", "-threads", 1, "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", 18, "-pix_fmt", "yuv420p", "-movflags", "+faststart", staging], 90)
        os.replace(staging, target)
    summary = log.strip().splitlines()[-1]
    return dict(frames=frames, fps=VIDEO_FPS, source_start=start, source=str(motion), engine=summary,
                metrics=common._fields(summary), camera=camera, camera_version=CAMERA_VERSION)
