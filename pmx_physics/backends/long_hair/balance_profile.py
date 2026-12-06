"""Choose fine-strand behaviour against an approved main-strand profile."""
import math
import os
import sys
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from ... import session
from . import balance_preview as preview, card_balance as rigging
from . import rigging as hair, sparse, sparse_profile
from . import prepare_motions

SELECTION_HINT = "看橙色碎发相对灰蓝主发的弯曲、换向和收回，从中选择一格。"
EXPORT_INPUT_KEYS = (*sparse_profile.EXPORT_INPUT_KEYS, "card_fitting")


def input_files(motions):
    files = sparse_profile.input_files(motions)
    files.update(card_fitting=Path(rigging.__file__), balance_profile=Path(__file__),
                 card_preview=Path(preview.__file__), card_solver=preview.engine())
    return files


def setup(origin, folder, args):
    source = session.read_json(origin / "session.json")
    if source.get("layout") != "sparse" or not source.get("active"):
        raise ValueError("碎发比较需要已完成至少一轮的 sparse 长发会话。")
    session.validate_inputs(source)
    result = session.read_json(origin / source["active"] / "round.json")
    chosen = session.get_pick(result, args.pick)
    segments = source["options"]["main_segments"] if args.segments is None else args.segments
    counts = list(args.card_counts) if args.card_counts else None
    defaults = (0., 1.5, 3.) if args.recovery_mode=="position" else (0., 1., 2.5)
    rates = list(args.recoveries or defaults)
    if segments < 1 or (counts and (min(counts) < 1 or counts != sorted(set(counts)))):
        raise ValueError("主发段数应为正整数，碎发三列须为递增的正整数。")
    if any(not math.isfinite(rate) or rate < 0 for rate in rates) or rates != sorted(set(rates)):
        raise ValueError("三行回弹应为递增的有限非负数值。")
    reference = dict(session=str(origin), round=source["active"], pick=chosen["title"],
                     params=chosen["params"], main_segments=segments, counts=counts, recoveries=rates,
                     recovery_mode=args.recovery_mode)
    record = folder / "session.json"
    current = None
    if record.exists():
        current = session.read_json(record)
        if current.get("layout") != "card_balance" or current.get("main_reference") != reference:
            raise ValueError("此目录已有另一组碎发设置，请选择新的 --out-session。")
        session.validate_inputs(current)
        if (folder / "template.pmx").is_file():
            return current
    elif any(p.name != ".picker.lock" and not p.name.startswith(".preparing-") for p in folder.iterdir()):
        raise ValueError("请指定空的 --out-session 目录。")
    with TemporaryDirectory(prefix=".preparing-", dir=folder) as temp:
        stage = Path(temp)
        template = stage / "template.pmx"
        copyfile(origin / "template.pmx", template)
        model = hair.load_pmx(template)
        main = source["chains"]
        selected = {b for strand in main for b in strand}
        cards = [p for p in hair._trim_paths(model, main) if not selected.intersection(p)]
        if not cards:
            raise ValueError("所选主发骨链下没有识别到附属碎发链。")
        longest = max(map(len, cards))
        if longest < 3:
            raise ValueError(f"碎发最长仅 {longest} 节，无法组成三个不同段数的对照列。")
        if counts is None:
            counts = [min(3, longest-2), min(8, longest-1), min(15, longest)]
        if max(counts) > longest:
            raise ValueError(f"碎发最长 {longest} 节，请降低 --card-counts。")
        opts = dict(source["options"], main_segments=segments, base_params=chosen["params"],
                    card_bones=cards, card_counts=counts, recoveries=rates, recovery_mode=args.recovery_mode)
        report = sparse.build_model(template, stage / "reference.pmx", main,
                                    dict(source["preview_options"], main_segments=segments), chosen["params"])
        opts["reference_main_masses"] = {str(r["bone"]):r["mass"] for chain in report["stations"][:len(main)] for r in chain}
        config = dict(version=1, type="long_hair", layout="card_balance", gravity=source["gravity"],
                      source=source["source"], source_sha256=source["source_sha256"], chains=main,
                      motions=source["motions"], options=opts, preview_options=dict(source["preview_options"], **opts),
                      grid=3, main_reference=reference, active=None)
        config["input_versions"] = session.input_versions(sys.modules[__name__], config["motions"])
        session.write_json(record, current or config)
        os.replace(template, folder / "template.pmx")
    return current or config


def session_candidates(size, parent, options):
    if parent:
        base = parent["params"]
        limit = max(map(len, options["card_bones"]))
        if size > limit:
            raise ValueError(f"碎发最多 {limit} 段，请降低 --grid。")
        centre = size // 2
        step = max(1, round(base["card_segments"] * .22))
        step = min(step, (limit - 1) // (size - 1))
        chosen = base["card_segments"]
        counts = [None] * size
        counts[centre] = chosen
        for col in range(size):
            if col != centre:
                target = chosen + (col-centre)*step
                counts[col] = min((n for n in range(1,limit+1) if n not in counts),
                                  key=lambda n: (abs(n-target), abs(n-chosen), n))
        rate = base["recovery"]
        if rate:
            rates = [float(f"{rate * 1.5**(i-centre):.6g}") for i in range(size)]
            rates[centre] = rate
        else:
            rates = [.5 * (i+1) for i in range(size)]
            rates[centre] = 0.
    else:
        counts, rates = options["card_counts"], options["recoveries"]
    cells = []
    for row, rate in enumerate(rates):
        for col, count in enumerate(counts):
            mode = "挂点回正" if options["recovery_mode"]=="position" else "局部角回弹"
            response = f"{mode} ×{rate:g}" if rate else "原弹簧"
            # Report requested segment caps. Individual short strands use every available head.
            cells.append(dict(id=len(cells), row=row, col=col, title=f"{chr(65+row)}{col+1}",
                              params=dict(card_segments=count,recovery=rate),
                              legend=f"灰蓝 · 主发 {options['main_segments']} 段     橙色 · 碎发",
                              caption=f"碎发 {count} 段   ·   {response}"))
    return cells
