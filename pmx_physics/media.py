"""Common output format for all preview grids."""
import os
from pathlib import Path
import shutil

WIDTH,HEIGHT,VIDEO_FPS=416,284,20


def ffmpeg_path():
    override=os.environ.get("FFMPEG")
    candidates=[override,shutil.which(override)] if override else [
        Path(__file__).resolve().parents[1]/"dist/ffmpeg.exe",shutil.which("ffmpeg"),
        Path("D:/_SOFTWARE/ffmpeg-4.3.1-win64-static/bin/ffmpeg.exe")]
    return next((Path(p) for p in candidates if p and Path(p).is_file()),None)
