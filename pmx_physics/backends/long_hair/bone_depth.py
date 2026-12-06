"""MC2-style depth at the original PMX bone heads in one selected hair forest."""
import math
import re

from .rigging import _END, _children


def bone_head_depths(model, paths, *, fixed_bones=None):
    """Return normalized rest-pose arc lengths, including the stationary mounts.

    Pass all strands that share the depth curve together. Include actual end
    bone heads in the metric even when they do not drive a rigid. A path may
    omit intermediate ancestors. Normally the first unselected parent is fixed.
    An explicit fixed set takes precedence over automatic mount recognition.
    """
    bones = model.bones

    def parent(index):
        if index not in range(len(bones)):
            raise ValueError(f"长发骨索引越界：{index}")
        value = bones[index].parent
        if value is None or value == -1:
            return None
        if value not in range(len(bones)):
            raise ValueError(f"长发骨 {index} 的父骨索引越界：{value}")
        return value

    selected = set()
    outer_pins = set()
    children = _children(model)
    for path in paths:
        if not path:
            continue
        selected.update(path)
        terminal = path[-1]
        parent(terminal)  # Validate before indexing the bone or its display connection.
        tips = children[terminal]
        # A PMX tail can be an arbitrary offset or a display pointer outside the
        # strand. Only a named terminal child with a real head measures arclength.
        for tip in tips:
            bone = bones[tip]
            linked = getattr(bones[terminal], "displayConnection", None) == tip
            if (linked or len(tips) == 1) and not children[tip] and any(
                _END.search(getattr(bone, field, "")) for field in ("name", "name_e")
            ):
                selected.add(tip)

        if fixed_bones is None:
            # _groups leaves the short 01 mounts of this rig in FK. In the
            # authored cloth these eight heads are moving depth samples, and
            # both the tie and its controller are marked fixed.
            root = path[0]
            mount = parent(root)
            match = re.fullmatch(r"TwinHair_([A-Z])_02_([LR])", getattr(bones[root], "name", ""), re.I)
            if mount is not None and match:
                lock, side = match.groups()
                tie = parent(mount)
                if (tie is not None and bones[mount].name.casefold() == f"TwinHair_{lock}_01_{side}".casefold()
                        and bones[tie].name.casefold() == f"TwinHair_0_{side}".casefold()):
                    selected.add(mount)
                    controller = parent(tie)
                    if controller is not None and bones[controller].name.casefold() == f"CTR_TwinHair_{side}".casefold():
                        outer_pins.add(controller)

        for start, end in zip(path, path[1:]):
            current = end
            visited = set()
            while current != start:
                if current is None or current in visited:
                    raise ValueError(f"长发骨 {end} 无法沿父骨回溯到 {start}。")
                visited.add(current)
                current = parent(current)
            selected.update(visited)

    if fixed_bones is None:
        fixed = {p for index in selected if (p := parent(index)) is not None and p not in selected}
        fixed.update(index for index in selected if parent(index) is None)
        fixed.update(outer_pins - selected)
    else:
        fixed = set(fixed_bones)
        if any(index not in range(len(bones)) for index in fixed):
            raise ValueError("长发固定骨索引越界。")

    lengths = dict.fromkeys(fixed, 0.)
    for index in selected:
        current = index
        pending = []
        visited = set()
        while current not in lengths:
            if current is None or current in visited:
                raise ValueError(f"长发骨 {index} 无法沿父骨回溯到固定挂点。")
            visited.add(current)
            pending.append(current)
            current = parent(current)
        for child in reversed(pending):
            edge = math.dist(bones[current].location, bones[child].location)
            if not math.isfinite(edge):
                raise ValueError(f"长发骨 {child} 的骨头位置无效。")
            lengths[child] = lengths[current] + edge
            current = child

    maximum = max(lengths.values(), default=0.)
    if maximum <= 1e-8:  # MagicaCloth2 Define.System.Epsilon
        return dict.fromkeys(lengths, 0.)
    return {index: value / maximum for index, value in lengths.items()}
