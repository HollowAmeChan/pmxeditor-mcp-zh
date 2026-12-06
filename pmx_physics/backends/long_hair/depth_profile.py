"""Factorial comparison of depth-dependent swing limits and shape recovery."""
import math
from pathlib import Path

from ...session import read_json
from . import balance_preview, bone_depth, card_balance, depth_law as rigging
from . import motion_list, prepare_motions, rigging as hair, sparse_preview, sparse_profile

SELECTION_HINT = "先看第一行的纯限位，再沿同一列看额外位置回正的影响。"
EXPORT_INPUT_KEYS = (*sparse_profile.EXPORT_INPUT_KEYS, "card_fitting", "depth_fitting")


def preview_for(options):
    return balance_preview if options["card_bones"] else sparse_preview


def input_files(motions):
    files = sparse_profile.input_files(motions)
    files.update(depth_profile=Path(__file__), depth_fitting=Path(rigging.__file__),
                 card_fitting=Path(card_balance.__file__), bone_depth=Path(bone_depth.__file__),
                 card_preview=Path(balance_preview.__file__), card_solver=balance_preview.engine())
    return files


def fit_options(args, path):
    chains, opts = sparse_profile.fit_options(args, path)
    main_count = args.segments if args.segments is not None else 12
    card_count = main_count if args.card_segments is None else args.card_segments
    selected = {b for chain in chains for b in chain}
    model = hair.load_pmx(path)
    cards = [chain for chain in hair._trim_paths(model, chains) if not selected.intersection(chain)]
    angle = 36. if args.max_angle is None else args.max_angle
    rate = 5. if args.return_rate is None else args.return_rate
    ratio = .16 if args.radius_ratio is None else args.radius_ratio
    if not (0 <= angle <= 180 and math.isfinite(rate) and rate >= 0 and 0 < ratio <= .5):
        raise ValueError("最大受控角为 0–180 度，回正率应为有限非负值，半径/总长须在 (0, 0.5]。")
    angle_curve = read_json(args.angle_curve) if args.angle_curve else rigging.DEFAULT_ANGLE_CURVE
    return_curve = read_json(args.return_curve) if args.return_curve else rigging.DEFAULT_RETURN_CURVE
    rigging.validate_curve(angle_curve, angle=True)
    rigging.validate_curve(return_curve)
    # Lists keep the settings identical before and after JSON round-tripping.
    return chains, dict(opts, main_segments=main_count, card_segments=card_count, card_bones=cards,
                        base_params=sparse_profile.candidates(3)[4]["params"],
                        max_angle=angle, return_rate=rate, radius_ratio=ratio,
                        angle_curve=[list(p) for p in angle_curve], return_curve=[list(p) for p in return_curve])


def _axis(size, kind, scale, upper):
    centre = size // 2
    axis = []
    for i in range(size):
        if i == centre:
            axis.append((kind, scale))
        else:
            # An off centre still offers active neighbours for the next round.
            value = min(upper, scale * 1.6**(i-centre))
            axis.append((kind or 2, float(f"{value:.6g}")))
    return axis


def session_candidates(size, parent, options):
    angle, rate = options["max_angle"], options["return_rate"]
    angle_only = rate == 0 and angle > 0
    if angle_only:
        count = size * size
        if parent:
            base = parent["params"]["max_angle"]
            centre = count // 2
            exponent = 1. / max(1, centre)
            # Keep the centre and use more smaller settings near the 180° boundary.
            free_upper = 180. / base
            step_up = min(1.5, free_upper)
            angles = [base * (1.5 if i < centre else step_up)**((i-centre)*exponent) for i in range(count)]
            if step_up == 1.:
                angles = [base * 1.5**(-i/(count-1)) for i in range(count)]
                angles[0], angles[centre] = angles[centre], angles[0]
        else:
            angles = [angle * 2**(-3 + 3*i/(count-1)) for i in range(count)]
        settings = [((2, float(f"{a:.7g}")), (0, 0.)) for a in angles]
    elif parent:
        p = parent["params"]
        limits = _axis(size, p["limit_kind"], p["max_angle"], 180.)
        returns = _axis(size, p["restore_kind"], p["restore_rate"], math.inf)
    else:
        kinds = (0, 2) if size == 2 else (0, 1, 2)
        limits, returns = [(k, angle) for k in kinds], [(k, rate) for k in kinds]
        if size == 4:
            limits.append((2, angle*.5))
            returns.append((2, rate*.5))
    if not angle_only:
        settings = [(limit, restore) for restore in returns for limit in limits]
    root_gain = options["angle_curve"][0][1]
    legend = (f"灰蓝 · 主发 {options['main_segments']} 段   橙色 · 碎发 {options['card_segments']} 段"
              if options["card_bones"] else f"主发 {options['main_segments']} 段")
    cells = []
    for index, ((lk, degrees), (rk, frequency)) in enumerate(settings):
        row, col = divmod(index, size)
        root_limit = 180. if root_gain == "free" else degrees * root_gain
        limit = ("摆角放开", f"恒角 ±{root_limit:g}°", f"深度角 {degrees:.4g}°")[lk]
        restore = ("回正关", f"恒回正 {frequency:g}", f"深度回正 {frequency:g}")[rk]
        cells.append(dict(id=index, row=row, col=col, title=f"{chr(65+row)}{col+1}",
                          params=dict(limit_kind=lk, max_angle=degrees, restore_kind=rk, restore_rate=frequency),
                          legend=legend, caption=f"{limit}   ·   {restore}"))
    return cells
