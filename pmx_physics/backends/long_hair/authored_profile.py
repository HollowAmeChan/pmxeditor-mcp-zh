"""Compare depth limits on the original hair segments across identical drives."""
from pathlib import Path

from . import authored_law as rigging
from . import depth_profile, motion_list, prepare_motions

preview_for = depth_profile.preview_for
EXPORT_INPUT_KEYS = (*depth_profile.EXPORT_INPUT_KEYS, "authored_fitting")
SELECTION_HINT = "横向看收紧角度与位置余量后的效果，纵向看挂点保护覆盖到哪里。各格使用相同的深度回正。"


def input_files(motions):
    files = depth_profile.input_files(motions)
    files.update(authored_profile=Path(__file__), authored_fitting=Path(rigging.__file__))
    return files


def fit_options(args, path):
    chains, options = depth_profile.fit_options(args, path)
    cards = options["card_bones"]
    # The fitter caps each strand at its own bone count. No uniform sampling
    # budget is imposed unless the caller asks for one.
    options["main_segments"] = args.segments or max(map(len, chains))
    options["card_segments"] = args.card_segments or max(map(len, cards), default=1)
    options["main_counts"] = [min(len(c), options["main_segments"]) for c in chains]
    options["card_counts"] = [min(len(c), options["card_segments"]) for c in cards]
    options["max_angle"] = 15. if args.max_angle is None else args.max_angle
    if args.guard_depths is not None:
        if len(args.guard_depths) != args.grid or not all(0 <= d <= 1 for d in args.guard_depths):
            raise ValueError("--guard-depths 每行需要一个 0 至 1 的深度值，数量须与 --grid 相同。")
        options["guard_depths"] = list(args.guard_depths)
    if args.angle_curve is None:
        options["angle_curve"] = [list(knot) for knot in rigging.DEFAULT_ANGLE_CURVE]
    if options["return_rate"] and len({gain for _, gain in options["return_curve"]}) == 1:
        if options["return_curve"][0][1] > 0:
            raise ValueError("长发回正曲线需要随深度变化。可将 --return-rate 设为 0 关闭回正。")
    return chains, options


def _counts(values):
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else f"{lo}–{hi}"


def _around(value, size, spacing, upper):
    # Keep the selected value in the centre of odd grids, including when it
    # lies on a boundary. Use the available side for the remaining samples.
    centre = size // 2
    first = min(max(0., value - spacing * centre), upper - spacing * (size - 1))
    samples = [round(first + spacing * i, 5) for i in range(size)]
    nearest = min(range(size), key=lambda i: abs(samples[i] - value))
    samples[nearest] = value
    samples[centre], samples[nearest] = samples[nearest], samples[centre]
    return samples


def session_candidates(size, parent, options):
    if parent:
        chosen = parent["params"]
        base = chosen["max_angle"]
        angles = _around(base, size, max(.5, base * .22), 180.)
        depths = _around(chosen["guard_depth"], size, .10, 1.)
    else:
        angle_factors = {2: (.4, 1.), 3: (.4, 2/3, 1.), 4: (.25, .5, .75, 1.)}
        coverage = {2: (.42, .70), 3: (.42, .56, .70), 4: (.35, .46, .58, .70)}
        angles = [round(options["max_angle"] * f, 6) for f in angle_factors[size]]
        depths = options.get("guard_depths", coverage[size])
    rate = options["return_rate"]
    legend = f"灰蓝 · 主发 {_counts(options['main_counts'])} 段"
    if options["card_counts"]:
        legend += f"   橙色 · 碎发 {_counts(options['card_counts'])} 段"
    legend += f"   深度回正 {rate:g}" if rate else "   回正关"
    cells = []
    for row, depth in enumerate(depths):
        for col, angle in enumerate(angles):
            guard = f"上部保护至 {depth:.0%}" if depth else "仅局部角限"
            cells.append(dict(id=len(cells), row=row, col=col, title=f"{chr(65+row)}{col+1}",
                              params=dict(max_angle=angle, guard_depth=depth, restore_rate=rate),
                              legend=legend, caption=f"{angle:g}°   ·   {guard}"))
    return cells
