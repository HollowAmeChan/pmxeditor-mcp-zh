"""Audition independently skinned locks without coupling neighboring strands."""
from pathlib import Path

from . import LABEL, SELECTION_HINT, fit_options as hair_options, input_files as hair_inputs
from . import independent as rigging, preview, review, styles
from . import motion_list, prepare_motions
from ..skirt.styles import ENDPOINTS, GRIDS


EXPORT_INPUT_KEYS = ("fitting", "hair_rigging", "shared_fitting")

# Stiffness, damping and mass use separate root and tip endpoints. Include
# strongly damped tips and lighter ends observed in authored MMD ponytails.
_ENDPOINTS = (
    (.20, .06, .48, .72, 1.30, .47),
    (.71, .15, .68, .94, 1.40, .36),
    (.40, .26, .93, .99, 1.20, .34),
    (.88, .75, .65, .84,  .83, .53),
    (.24, .63, .60, .92,  .78, 1.16),
    (.61, .29, .38, .67, 1.76, .44),
    (.53, .32, .77, .93, 1.00, .65),
    (.73, .50, .94, .98, 1.60, .48),
    (.36, .72, .40, .97,  .68, 1.48),
    (.81, .13, .94, .58, 2.20, .31),
    (.62, .78, .65, .91,  .91, 1.27),
    (.30, .75, .72, .86, 1.25, 1.90),
    (.40, .10, .56, .81,  .72, 2.10),
    (.53, .30, .87, .99,  .91, 2.12),
    (.82, .43, .89, .93, 1.62, 1.64),
    (.96, .86, .98, .99, 1.56, .86),
)


def candidates(size, parent=None):
    cells = styles.candidates(size, parent)
    if parent is None:
        for cell, index in zip(cells, GRIDS[size]):
            cell["params"] = dict(zip(ENDPOINTS, _ENDPOINTS[index]))
    return cells


def first_round_pool(size):
    return candidates(4)


select_first_round = styles.select_first_round


def fit_options(args, path):
    chains, options = hair_options(args, path)
    return chains, dict(options, lift_support=args.lift_support)


def input_files(motions):
    files = hair_inputs(motions)
    files["hair_rigging"] = files["fitting"]
    files["fitting"] = Path(rigging.__file__)
    files["independent_profile"] = Path(__file__)
    return files
