"""Rest-pose distances before rigid-body sampling, across a branching hair forest."""
from math import isclose
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmx_physics.backends.long_hair.bone_depth import bone_head_depths


def main():
    # 0--1--2 bends 90 degrees before the fork at 2. Children 3 and 5
    # are equidistant, 4 and 6 are unequal tips. The separate root 7
    # intentionally sits far away, with a short independent strand.
    tree = [(-1, (0, 0, 0)), (0, (1, 0, 0)), (1, (1, 2, 0)),
            (2, (1, 2, 2)), (3, (1, 3, 2)), (2, (3, 2, 0)),
            (5, (3, 6, 0)), (-1, (50, 0, 0)), (7, (50, 3, 0))]
    model = SimpleNamespace(bones=[SimpleNamespace(parent=p, location=loc) for p, loc in tree])
    paths = [[1, 2, 3, 4], [5, 6], [8]]
    full = bone_head_depths(model, paths)
    for index, length in enumerate([0, 1, 3, 5, 6, 5, 9, 0, 3]):
        assert isclose(full[index], length / 9), (index, full)
    assert full == bone_head_depths(model, [[8], [5, 6], [1, 4]])
    assert full == bone_head_depths(model, [[4], [6], [8]], fixed_bones={0, 7})
    assert len(model.bones) == len(tree)

    # An authored fixed point inside the hair restarts distance in its subtree.
    pinned = bone_head_depths(model, paths, fixed_bones={0, 2, 7})
    assert pinned[2] == 0 and pinned[4] == .5 and pinned[6] == 1

    # Zero-length coincident heads occur at mounting bones. The result stays finite.
    model.bones[1].location = model.bones[0].location
    assert bone_head_depths(model, [[1]]) == {0: 0, 1: 0}
    model.bones[0].parent = 1
    for paths, fixed in (([[0, 1]], None), ([[4], [8]], {7}), ([[8, 6]], {7})):
        try:
            bone_head_depths(model, paths, fixed_bones=fixed)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid hair ancestry was accepted")

    # Auto-selection leaves bone 01 in FK and skips its unweighted real end.
    # The unrelated accessory end attached to the tie is outside the selection.
    named = [(-1, "CTR_TwinHair_L", 0), (0, "TwinHair_0_L", 10),
             (1, "TwinHair_A_01_L", 11), (2, "TwinHair_A_02_L", 12),
             (3, "TwinHair_A_03_L", 13), (4, "TwinHair_A_03_L_end", 14),
             (1, "cat_end", 99)]
    model = SimpleNamespace(bones=[SimpleNamespace(parent=p, name=name, location=(x, 0, 0))
                                   for p, name, x in named])
    assert bone_head_depths(model, [[3, 4]]) == {0: 0, 1: 0, 2: .25, 3: .5, 4: .75, 5: 1}
    assert bone_head_depths(model, [[3, 4]], fixed_bones={2}) == {2: 0, 3: 1/3, 4: 2/3, 5: 1}
    # Explicitly point the tail at an unrelated bone, not a child. A display
    # offset or arbitrary connection cannot create a new cloth depth sample.
    model.bones[4].displayConnection = 6
    model.bones[5].name = "decoration"
    assert bone_head_depths(model, [[3, 4]]) == {0: 0, 1: 0, 2: 1/3, 3: 2/3, 4: 1}
    print("Hair bone-head depth, curved skipped edges, branches, and multiple mounts passed")


if __name__ == "__main__":
    main()
