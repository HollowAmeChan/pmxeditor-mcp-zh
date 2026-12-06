"""A controlled audition of joint stiffness, body damping, and segment mass."""
from pathlib import Path

from . import balance_preview, card_balance, depth_law, motion_list, prepare_motions
from . import rigging as hair, sparse_preview, sparse_profile, traditional_law as rigging

SELECTION_HINT = "九宫格用 B2 对照 A、C 两行的单项变化。观察转身停摆、换向弯曲与发梢摆幅。"
EXPORT_INPUT_KEYS = (*sparse_profile.EXPORT_INPUT_KEYS, "card_fitting", "depth_fitting", "traditional_fitting")

# Each low/middle/high setting specifies a root and tip endpoint. A nine-cell
# first round contains six one-factor comparisons and two combined profiles.
LEVELS = {
    "stiffness": ((.16, .03), (.56, .32), (.96, .82)),
    "damping": ((.14, .04), (.60, .42), (.94, .86)),
    "mass": ((.45, .12), (1., 1.), (2.20, 6.)),
}
CENTRE = (1, 1, 1)
ROOT_WEIGHTED = dict(stiffness_root=.985, stiffness_tip=.81, damping_root=.995,
                     damping_tip=.98, mass_root=16., mass_tip=.015)
NINE = ((1, 0, 1), (0, 1, 1), (1, 1, 0),
        (0, 0, 2), CENTRE,    (2, 2, 0),
        (1, 2, 1), (2, 1, 1), (1, 1, 2))
GRIDS = {
    2: (CENTRE, (1, 0, 1), (2, 1, 1), (1, 1, 2)),
    3: NINE,
    4: (*NINE, (0, 0, 0), (0, 2, 0), (0, 2, 2), (2, 0, 0), (2, 0, 2), (2, 2, 2), (0, 1, 2)),
}


def fit_options(args, path):
    chains, options = sparse_profile.fit_options(args, path)
    model = hair.load_pmx(path)
    selected = {bone for chain in chains for bone in chain}
    cards = [chain for chain in hair._trim_paths(model, chains) if not selected.intersection(chain)]
    options.update(card_bones=cards, main_segments=args.segments or max(map(len, chains)),
                   card_segments=args.card_segments or max(map(len, cards), default=1))
    return chains, options


def preview_for(options):
    return balance_preview if options["card_bones"] else sparse_preview


def input_files(motions):
    files = sparse_profile.input_files(motions)
    files.update(traditional_profile=Path(__file__), traditional_fitting=Path(rigging.__file__),
                 depth_fitting=Path(depth_law.__file__), card_fitting=Path(card_balance.__file__),
                 card_preview=Path(balance_preview.__file__),
                 card_solver=balance_preview.engine())
    return files


def _nearby(value, factor, level):
    if level == 1:
        return value
    if factor == "mass":
        return round(value * (1.6 if level == 2 else 1 / 1.6), 6)
    return round(value + .28 * (1 - value) if level == 2 else .72 * value, 6)


def session_candidates(size, parent, options):
    cells = []
    for i, levels in enumerate(GRIDS[size]):
        params = {}
        for (factor, endpoints), level in zip(LEVELS.items(), levels):
            for j, end in enumerate(("root", "tip")):
                key = f"{factor}_{end}"
                params[key] = _nearby(parent["params"][key], factor, level) if parent else endpoints[level][j]
        if not parent and levels == (0, 0, 2):
            params = ROOT_WEIGHTED.copy()
        row, col = divmod(i, size)
        legend = "各列对照 B2    ① 阻尼    ② 硬度    ③ 质量" if size == 3 else "相邻关节 · 主发与碎发独立"
        cells.append(dict(id=i, row=row, col=col, title=f"{chr(65+row)}{col+1}",
                          params=params, legend=legend))
    return cells
