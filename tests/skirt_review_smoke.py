"""Exercise the optional review independently of the native renderer."""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmx_physics.backends.skirt import review, styles


def main():
    first = styles.first_round_pool(3)
    second = styles.candidates(3, first[6])
    seen = first + second
    for anchor in (second[0], second[4], first[-1]):
        cells = review.pool(anchor, seen)
        assert len(cells) == 33 and cells[0]["params"] == anchor["params"]
        old = {tuple(c["params"].values()) for c in seen}
        new = {tuple(c["params"].values()) for c in cells[1:]}
        assert len(new) == 32 and not (new & old)
        assert review.pool(anchor, seen) == cells
        for params in new:
            assert all(0 <= x <= 1 for x in params[:4])
            assert all(.2 <= x <= 5 for x in params[4:])

    names = ("knee", "sway", "turn", "jump")
    # Use a response unrelated to the order of the coordinates to catch
    # selectors that accidentally use parameter distance despite live signatures.
    rng = np.random.default_rng(25)
    views = [{m: {"signature": rng.normal(size=24).tolist()} for m in names} for _ in cells]
    order, info = review.select(cells, views)
    fallback, neutral = review.select(cells, [])
    assert order[4] == fallback[4] == 0
    assert len(set(order)) == len(set(fallback)) == 9
    assert order != fallback
    assert info["method"] == "motion_silhouette_stratified" and info["motion_ids"] == list(names)
    assert neutral["method"] == "parameter_distance_stratified"
    assert review.select(cells, views) == (order, info)
    anchor = info["grid"]["B2"]
    assert anchor == {"band": "anchor", "distance": 0.}
    near, middle, far = ([c["distance"] for c in info["grid"].values() if c["band"] == band]
                         for band in ("near", "middle", "far"))
    assert [len(near), len(middle), len(far)] == [2, 3, 3]
    assert max(near) <= min(middle) <= max(middle) <= min(far)
    flat = [{m: {"signature": [2.] * 24} for m in names} for _ in cells]
    assert review.select(cells, flat) == (fallback, neutral)
    print("PMX third-round candidate and response selection passed")


if __name__ == "__main__":
    main()
