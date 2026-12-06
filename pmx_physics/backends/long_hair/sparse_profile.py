"""Audition fewer articulated stations on the original, individually weighted hair strands."""
from pathlib import Path

import numpy as np

from . import bone_depth, independent_profile, sparse as rigging, sparse_preview as preview
from . import LABEL, SELECTION_HINT, motion_list, prepare_motions, review, styles
from ..skirt.styles import ENDPOINTS, GRIDS

EXPORT_INPUT_KEYS = ("fitting", "bone_depth", "hair_rigging", "shared_fitting")

# Sample different bends along the lock, settling times and loads on the tips.
# The centre reference is also the starting point for the optional wider review.
_ENDPOINTS = (
    (.03, .04, .12, .23, 1.05, 1.25),
    (.98, .03, .64, .28, 1.30,  .38),
    (.12, .14, .96, .98,  .72, 1.45),
    (.96, .96, .68, .74,  .90,  .56),
    (.06, .95, .70, .66,  .87, 1.40),
    (.58, .08, .13, .24, 2.10,  .40),
    (.54, .35, .63, .81, 1.05,  .78),
    (.85, .48, .94, .98, 1.65,  .44),
    (.28, .78, .11, .94,  .58, 2.25),
    (.86, .06, .96, .11, 2.40,  .37),
    (.65, .92, .45, .80,  .64, 1.75),
    (.14, .88, .24, .33, 1.15, 2.60),
    (.27, .06, .42, .23,  .65, 3.10),
    (.51, .18, .89, .98,  .78, 2.80),
    (.76, .53, .74, .71, 1.85, 2.00),
    (.99, .96, .98, .99, 2.00, 1.55),
)


def fit_options(args, path):
    chains, options = independent_profile.fit_options(args, path)
    for name, value, default in (("main_segments", args.segments, 5),
                                 ("card_segments", args.card_segments, 3)):
        if value is not None and value < 1:
            raise ValueError("每条物理骨链至少需要一段。")
        options[name] = default if value is None else value
    if args.depth_pins is not None:
        options["depth_pins"] = sorted(set(args.depth_pins))
    return chains, options


def candidates(size, parent=None):
    cells = styles.candidates(size, parent)
    if parent is None:
        for cell, index in zip(cells, GRIDS[size]):
            cell["params"] = dict(zip(ENDPOINTS, _ENDPOINTS[index]))
    return cells


def first_round_pool(size):
    return candidates(4)


def select_first_round(size, cells, views):
    # Compare proximal, middle and distal motion on comparable scales. A large
    # tip excursion alone can otherwise hide all differences near the head.
    weighted = [{} for _ in views]
    for motion in views[0]:
        records = [view[motion] for view in views]
        samples = np.asarray([record["signature"] for record in records]).reshape(len(views), -1, 3, 3)
        span = np.median([np.hypot(r["high_x"]-r["low_x"], r["high_y"]-r["low_y"]) for r in records])
        spread = np.sqrt(samples.var(axis=0).mean(axis=(0, 2)))
        gain = np.clip(spread.max() / np.maximum(spread, max(.005*span, 1e-7)), 1., 6.)
        for view, record, sample in zip(weighted, records, samples):
            view[motion] = dict(record, signature=(sample * gain[:, None]).ravel())
    indices, info = styles.select_first_round(size, cells, weighted)
    return indices, dict(info, bands=["proximal", "middle", "distal"])


def input_files(motions):
    files = independent_profile.input_files(motions)
    files["dense_fitting"] = files["fitting"]
    files["hair_preview"] = files["preview"]
    files.update(fitting=Path(rigging.__file__), bone_depth=Path(bone_depth.__file__),
                 sparse_profile=Path(__file__), preview=Path(preview.__file__), solver=preview._engine())
    return files
