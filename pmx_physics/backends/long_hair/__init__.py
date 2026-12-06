"""Fit independently rooted long strands, including single and twin ponytails."""
from importlib import import_module
from pathlib import Path

from ..skirt import motion_list, prepare_motions, selected_chains
from .styles import candidates, first_round_pool, select_first_round


LABEL = "长发"
SELECTION_HINT = "比较发根随头转动、发束中段弯曲和发梢在换向或落地后的回摆。"
EXPORT_INPUT_KEYS = ("fitting", "shared_fitting")


def __getattr__(name):
    if name in ("preview", "rigging"):
        return import_module(f"{__name__}.{name}")
    if name == "review":
        # Review explores the same six normalized endpoints around a prior choice.
        return import_module("..skirt.review", __name__)
    raise AttributeError(name)


def fit_options(args, path):
    from . import rigging

    info = rigging.inspect_model(path)
    if not args.chains and not info["groups"]:
        raise ValueError("未识别到长发骨组，请用 inspect --details 查看骨名，并用 --chains 指定发根到发梢的骨链。")
    chains, _ = selected_chains(args, info)
    # Thigh indices are used solely to reproduce the shared, model-scaled drives.
    return chains, dict(left_leg=info["legs"]["left"], right_leg=info["legs"]["right"], show_legs=False)


def input_files(motions):
    from .. import skirt
    from ..skirt import drives, preview as shared_preview, rigging as shared_rigging, styles as shared_styles
    from . import preview, rigging, styles

    files = {
        "fitting": Path(rigging.__file__),
        "styles": Path(styles.__file__),
        "preview": Path(preview.__file__),
        "drives": Path(drives.__file__),
        "profile": Path(__file__),
        "shared_profile": Path(skirt.__file__),
        "shared_preview": Path(shared_preview.__file__),
        "shared_fitting": Path(shared_rigging.__file__),
        "shared_styles": Path(shared_styles.__file__),
        "solver": preview._engine(),
    }
    for motion in motions:
        key = motion["id"]
        files["motion:" + key] = None if key in drives.PRESETS else Path(key)
    return files
