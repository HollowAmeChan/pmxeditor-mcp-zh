"""Audition continuous root-to-tip envelopes with all authored joints active."""
import math
from pathlib import Path

from . import authored_profile, continuous_law as rigging, motion_list, prepare_motions

preview_for = authored_profile.preview_for
EXPORT_INPUT_KEYS = (*authored_profile.EXPORT_INPUT_KEYS, "continuous_fitting")
SELECTION_HINT = "看弯曲有没有集中在某一节，再看发梢还保留多少摆幅。"


def input_files(motions):
    files = authored_profile.input_files(motions)
    files.update(continuous_profile=Path(__file__), continuous_fitting=Path(rigging.__file__))
    return files


def _root_slack(angle):
    return .7 * math.sin(math.radians(angle) / 2)


def fit_options(args, path):
    chains, options = authored_profile.fit_options(args, path)
    options["max_angle"] = 10. if args.max_angle is None else args.max_angle
    if args.angle_curve is None:
        options["angle_curve"] = [list(p) for p in rigging.DEFAULT_ANGLE_CURVE]
    if any(value == "free" for _, value in options["angle_curve"]) or options["max_angle"] >= 180:
        raise ValueError("整链保护的各节需要有限角窗。请用小于 180° 的最大角和数值曲线。")
    if args.tip_slacks is not None:
        minimum = _root_slack(options["max_angle"])
        if len(args.tip_slacks) != args.grid or not all(0 < x < 2 and x >= minimum for x in args.tip_slacks):
            raise ValueError(f"--tip-slacks 每列需要一个正数，须不小于根部余量 {minimum:.4g} 且小于 2。")
        options["tip_slacks"] = list(args.tip_slacks)
    return chains, options


def session_candidates(size, parent, options):
    angle = options["max_angle"]
    minimum = _root_slack(angle)
    if parent:
        base = parent["params"]
        first = max(0., base["tip_slack"] - minimum)
        shifted = authored_profile._around(first, size, .12, 1.99999 - minimum)
        slacks = [max(.000001, minimum + s) for s in shifted]
        slacks[size//2] = base["tip_slack"]
        offsets = authored_profile._around(base["release_power"] - 1, size, .35, 3.)
        powers = [1+p for p in offsets]
        powers[size//2] = base["release_power"]
    else:
        tip_ranges = {2: (.35, .85), 3: (.35, .60, .85), 4: (.30, .50, .70, .90)}
        powers = {2: (1., 3.), 3: (1., 2., 3.), 4: (1., 1.5, 2., 3.)}[size]
        slacks = options.get("tip_slacks", tip_ranges[size])
        if "tip_slacks" not in options and slacks[0] < minimum:
            slacks = [minimum + (s-slacks[0])/(1.-slacks[0])*(1.-minimum) for s in slacks]
    rate = options["return_rate"]
    legend = f"主发 {authored_profile._counts(options['main_counts'])} 段"
    if options["card_counts"]:
        legend += f"   碎发 {authored_profile._counts(options['card_counts'])} 段"
    legend += f"   局部 {angle:g}°"
    legend += f"   深度回正 {rate:g}" if rate else "   回正关"
    cells = []
    for row, power in enumerate(powers):
        curve = {1.: "线性", 2.: "平方", 3.: "立方"}.get(power, f"深度^{power:g}")
        for col, slack in enumerate(slacks):
            cells.append(dict(id=len(cells), row=row, col=col, title=f"{chr(65+row)}{col+1}",
                              params=dict(max_angle=angle, tip_slack=slack, restore_rate=rate, release_power=power),
                              legend=legend, caption=f"{curve}渐宽   ·   梢端余量 {slack:.0%}"))
    return cells
