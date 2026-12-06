"""Check that all rounds use the selected long-hair endpoints and motion features."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pmx_physics.profiles import profile


def main():
    hair = profile("long_hair")
    pool = hair.first_round_pool(3)
    assert len(pool) == 16
    profiles = [list(cell["params"].values()) for cell in pool]
    assert len({tuple(p) for p in profiles}) == 16
    for stiffness_root, stiffness_tip, damping_root, damping_tip, mass_root, mass_tip in profiles:
        assert all(0 <= x <= 1 for x in (stiffness_root, stiffness_tip, damping_root, damping_tip))
        assert min(mass_root, mass_tip) > 0

    # Identical motion traces for the first two candidates: these may never
    # both occupy the final grid when nine distinct measured responses exist.
    motions = hair.motion_list(None)
    assert [m["id"] for m in motions] == ["knee", "sway", "turn", "jump"]
    views = [{m["id"]: dict(signature=[float(max(1, i)), i % 2 if i >= 2 else 0],
                            low_x=-1., high_x=1., low_y=0., high_y=4.) for m in motions}
             for i in range(len(pool))]
    ids, selection = hair.select_first_round(3, pool, views)
    assert selection["motions"] == 4 and selection["method"] == "long_hair_motion_signature"
    assert len(set(ids)) == 9 and not {0, 1}.issubset(ids)
    center = pool[ids[4]]["params"]
    assert list(center.values()) == [.67, .38, .72, .62, 1., .75]
    first_pick = pool[ids[0]]
    second = hair.candidates(3, first_pick)
    assert len(second) == 9 and second[4]["params"] == first_pick["params"]
    second_pick = second[7]
    third = hair.review.pool(second_pick, pool + second)
    assert third[0]["params"] == second_pick["params"]
    assert len(third) == 33
    old = {tuple(c["params"].values()) for c in pool + second}
    assert not old.intersection(tuple(c["params"].values()) for c in third[1:])
    print("Long hair parameters, motion selection and review passed")


if __name__ == "__main__":
    main()
