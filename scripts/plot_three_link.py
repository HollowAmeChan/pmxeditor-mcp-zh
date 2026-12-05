"""Plot native Fix exports of tests/fixtures/three-link.pmx (numpy, scipy, matplotlib, Pillow)."""
import argparse
from pathlib import Path
import struct

import numpy as np
from PIL import Image
import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from scipy.spatial.transform import Rotation, Slerp


BONES = ("boneA", "boneB", "boneC")
LINK_NAMES = ("近端 A", "中段 B", "末段 C")
COLORS = ("#176da4", "#07816f", "#bd541c")
REST_STEP = np.array([1., -1., 0.])
REST_TIP = np.array([1., -1., .04])
RECORD = struct.Struct("<15sI3f4f64s")


def read_fixture_motion(path):
    raw = path.read_bytes()
    if len(raw) < 54 or raw[:30].split(b"\0")[0] != b"Vocaloid Motion Data 0002":
        raise ValueError(f"{path}: expected a VMD 0002 file")
    tracks = {name: {} for name in ("root", *BONES)}
    count, = struct.unpack_from("<I", raw, 50)
    if 54 + count * RECORD.size > len(raw):
        raise ValueError(f"{path}: incomplete VMD bone table")
    for name, frame, *pose, curve in RECORD.iter_unpack(raw[54:54 + count * RECORD.size]):
        name = name.partition(b"\0")[0].decode("cp932")
        if name not in tracks:
            continue
        if frame in tracks[name]:
            raise ValueError(f"{path}: duplicate {name} key at frame {frame}")
        if name == "root" and (curve[:4] != curve[4:8] or curve[8:12] != curve[12:16]):
            raise ValueError(f"{path}: fixture renderer expects linear interpolation on root")
        tracks[name][frame] = pose

    # Root is the driven bone. The three physical bones have a recorded local key on every frame.
    if not all(tracks.values()):
        raise ValueError(f"{path}: expected root and all three bone tracks")
    root_frames = sorted(tracks["root"])
    frames = np.arange(max(tracks[BONES[-1]]) + 1)
    if root_frames[0] != 0 or root_frames[-1] != frames[-1]:
        raise ValueError(f"{path}: root and physical bake cover different frame ranges")
    root = np.array([tracks["root"][f] for f in root_frames])
    rot = Slerp(root_frames, Rotation.from_quat(root[:, 3:]))(frames)
    head = np.column_stack([np.interp(frames, root_frames, axis) for axis in root[:, :3].T])
    head += [0., 10., 0.]
    heads, local = [], []
    for index, name in enumerate(BONES):
        if set(tracks[name]) != set(frames):
            raise ValueError(f"{path}: incomplete native Fix track {name}")
        pose = np.array([tracks[name][f] for f in frames])
        head = head + rot.apply(pose[:, :3] + (REST_STEP if index else 0.))
        local_rotation = Rotation.from_quat(pose[:, 3:])
        rot = rot * local_rotation
        heads.append(head)
        local.append(local_rotation)
    # Vertices 0, 3 and 6 lie at the physical bone origins. Vertex 8 is the skinned tip.
    heads.append(head + rot.apply(REST_TIP))
    return np.stack(heads, axis=1), local


def render(first, second, output):
    samples = [read_fixture_motion(path) for path in (first, second)]
    if len(samples[0][0]) != len(samples[1][0]):
        raise ValueError("Fix frame ranges differ")
    points = np.stack([case[0] for case in samples])
    angle_diff = [np.rad2deg((left.inv() * right).magnitude())
                  for left, right in zip(samples[0][1], samples[1][1])]
    tip_diff = np.linalg.norm(points[0, :, -1] - points[1, :, -1], axis=1)
    frames = np.arange(points.shape[1])
    font = next((name for name in ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei")
                 if any(f.name == name for f in font_manager.fontManager.ttflist)), None)
    if not font:
        raise RuntimeError("Install a Chinese font such as Noto Sans CJK SC to render the labels.")
    plt.rcParams.update({"font.family": font, "axes.unicode_minus": False})
    fig = plt.figure(figsize=(9.8, 4.95), dpi=100, facecolor="#f7f8f6")
    fig.text(.035, .925, "三节骨链的原生物理回放", fontsize=20, weight="bold", color="#172c35")
    fig.text(.036, .865, "同一根骨驱动   /   30 帧每秒   /   默认场景重力   /   无碰撞", fontsize=11, color="#475d67")
    stamp = fig.text(.962, .932, "", ha="right", fontsize=12, color="#294552", animated=True)
    panels = [fig.add_axes([x, .22, .254, .54]) for x in (.028, .285)]
    rest = np.array([[0., 10.], [1., 9.], [2., 8.], [3., 7.]])
    xy = np.vstack([points[..., :2].reshape(-1, 2), rest])
    lo, hi = xy.min(axis=0) - .3, xy.max(axis=0) + .3
    drawings = []
    for axis, label in zip(panels, ("原始角度限位", "零角度限位")):
        axis.set(title=label, xlim=(lo[0], hi[0]), ylim=(lo[1], hi[1]), aspect="equal")
        axis.set_axis_off()
        axis.plot(*rest.T, color="#bcc4bf", ls="--", lw=1, zorder=0)
        trail, = axis.plot([], [], color=COLORS[-1], alpha=.45, lw=1.5, animated=True)
        links = [axis.plot([], [], "-", color=color, lw=4.5, solid_capstyle="round", animated=True)[0]
                 for color in COLORS]
        dots, = axis.plot([], [], "o", color="white", mec="#2b424e", mew=1.5, ms=6, animated=True)
        drawings.append((trail, links, dots))
    for i, (name, color) in enumerate(zip(LINK_NAMES, COLORS)):
        fig.text(.073 + i * .159, .16, "●  " + name, color=color, fontsize=11, weight="bold")
    fig.text(.041, .067, "正视图 · 虚线为静止姿态，细线为末端最近 15 帧的轨迹", fontsize=9, color="#536772")

    plots = [fig.add_axes([.619, y, .345, .215], facecolor="#f7f8f6") for y in (.555, .195)]
    cursors = []
    for axis, curves, colors, title in ((plots[0], angle_diff, COLORS, "各节局部旋转差（度）"),
                                         (plots[1], [tip_diff], ["#4d5c75"], "自由端三维间距（PMX 单位）")):
        for curve, color in zip(curves, colors):
            axis.plot(frames, curve, color=color, lw=1.8)
        axis.set_title(title, fontsize=11, loc="left", pad=6, weight="bold", color="#223d48")
        axis.set_xlim(0, frames[-1])
        axis.set_ylim(bottom=0)
        axis.tick_params(labelsize=8, colors="#526371")
        axis.spines[["top", "right"]].set_visible(False)
        axis.spines[["left", "bottom"]].set_color("#a5b0b3")
        axis.grid(axis="y", alpha=.22)
        cursors.append(axis.axvline(0, ls="--", lw=1.1, color="#616b73", animated=True))
    plots[1].set_xlabel("VMD 帧", fontsize=9)
    fig.canvas.draw()
    background = fig.canvas.copy_from_bbox(fig.bbox)
    images = []
    for f in frames:
        fig.canvas.restore_region(background)
        stamp.set_text(f"第 {f:02d} / {frames[-1]} 帧")
        fig.draw_artist(stamp)
        for case, (trail, links, dots) in enumerate(drawings):
            pose = points[case, f, :, :2]
            trail.set_data(*points[case, max(0, f-14):f+1, -1, :2].T)
            dots.set_data(*pose.T)
            fig.draw_artist(trail)
            for i, line in enumerate(links):
                line.set_data(*pose[i:i+2].T)
                fig.draw_artist(line)
            fig.draw_artist(dots)
        for line in cursors:
            line.set_xdata((f, f))
            fig.draw_artist(line)
        images.append(Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()))
    plt.close(fig)
    durations = np.diff(np.round(np.arange(len(images)+1)*1000/30).astype(int)).tolist()
    images[0].save(output, format="WEBP", save_all=True, append_images=images[1:],
                   loop=0, duration=durations, quality=85, method=3)
    for name, values in zip((*BONES, "tip distance"), (*angle_diff, tip_diff)):
        print(f"{name}: peak {values.max():.4f} at frame {values.argmax()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("free", "locked", "output"):
        parser.add_argument(arg, type=Path)
    options = parser.parse_args()
    render(options.free, options.locked, options.output)
