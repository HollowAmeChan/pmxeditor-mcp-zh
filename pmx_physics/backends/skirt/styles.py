"""First-round skirt styles and local variations around a selected depth profile."""
import math
from itertools import combinations


ENDPOINTS = ("stiffness_root", "stiffness_tip", "damping_root", "damping_tip", "mass_root", "mass_tip")

# Each entry contains root and tip endpoints for stiffness, damping and relative mass.
# Include top-heavy, hem-weighted and reinforced-hem shapes as well as even drapes.
PROFILES = (
    (.28, .03, .28, .04, .52, .22),
    (.97, .04, .83, .08, .72, .24),
    (.60, .28, .97, .83, .68, .29),
    (.98, .86, .56, .23, .48, .30),
    (.26, .66, .44, .22, .84, 1.35),
    (.32, .21, .64, .54, 1.32, 1.12),
    (.76, .31, .75, .39, 1.10, .75),
    (.98, .44, .92, .57, 1.28, .72),
    (.34, .72, .16, .86, .74, 1.54),
    (.95, .13, .93, .26, 3.35, .40),
    (.79, .89, .58, .79, 1.08, 1.50),
    (.36, .86, .62, .59, 1.30, 2.60),
    (.48, .08, .49, .12, .90, 3.60),
    (.52, .28, .81, .91, .92, 3.72),
    (.88, .48, .88, .74, 1.75, 2.90),
    (.99, .94, .97, .89, 2.45, 1.95),
)

REFERENCE = 6
GRIDS = {
    2: (0, 1, 12, 15),
    3: (0, 1, 3, 4, REFERENCE, 7, 12, 14, 15),
    4: tuple(range(len(PROFILES))),
}


def _refine(parent, x, y):
    base = parent["params"]
    if x == y == 0:
        return base.copy()
    # The four axial neighbors isolate stiffness and damping. At the corners
    # compare mass alone or shift stiffness/damping between waist and hem.
    overlap = min(abs(x), abs(y))
    stiffness = math.copysign(abs(x) - overlap, x)
    damping = math.copysign(abs(y) - overlap, y)
    mass = math.copysign(overlap, x) if x*y > 0 else 0
    gradient = math.copysign(overlap, x) if x*y < 0 else 0
    values = {}
    for end, sign in (("root", 1), ("tip", -1)):
        for kind, delta in (("stiffness", .14*stiffness + .12*gradient*sign),
                            ("damping", .16*damping + .08*gradient*sign)):
            key = kind + "_" + end
            values[key] = round(min(1., max(0., base[key]+delta)), 5)
        key = "mass_" + end
        values[key] = round(base[key] * 1.45**mass, 5)
    return {key:values[key] for key in ENDPOINTS}


def candidates(size, parent=None):
    cells = []
    for index, profile_index in enumerate(GRIDS[size]):
        row, col = divmod(index, size)
        if parent:
            params = _refine(parent, 2*col/(size-1)-1, 2*row/(size-1)-1)
        else:
            params = dict(zip(ENDPOINTS, PROFILES[profile_index]))
        cells.append(dict(id=index, title=f"{chr(65+row)}{col+1}", row=row, col=col, params=params))
    return cells


def first_round_pool(size):
    return candidates(4)


def select_first_round(size, cells, views):
    """Select visibly different motion responses while retaining a medium-weight reference."""
    import numpy as np

    count = size*size
    fallback = list(GRIDS[size])
    info = dict(tested=len(cells), selected=count)
    if count == len(cells):
        return fallback, dict(info,method="all_profiles")
    distances = []
    for motion in views[0]:
        vectors = [v[motion].get("signature") for v in views]
        if not all(vector is not None and len(vector) for vector in vectors):
            continue
        features = np.asarray(vectors,dtype=float)
        if not np.isfinite(features).all():
            raise ValueError("候选在动作中出现无效轮廓，无法比较。")
        delta = features[:,None,:] - features[None,:,:]
        rms = np.sqrt(np.mean(delta**2,axis=2))
        typical = np.median(rms[np.triu_indices(len(cells),1)])
        # Small numeric differences on a stationary garment should not outweigh a full dance.
        span = np.median([math.hypot(v[motion]["high_x"]-v[motion]["low_x"],
                                      v[motion]["high_y"]-v[motion]["low_y"]) for v in views])
        if np.max(rms) > max(span*.001, 1e-7):
            distances.append(rms/max(typical,span*.015,1e-7))
    if not distances:
        return fallback, dict(info,method="preset_fallback")
    distance = np.mean(distances,axis=0)
    # There are at most C(16,9) subsets. Maximize the closest pair, then coverage
    # of all tested responses and mean separation. Keep an ordinary fabric as a reference.
    neutral = REFERENCE
    groups = np.array([g for g in combinations(range(len(cells)),count) if neutral in g])
    rows,cols = np.triu_indices(count,1)
    paired = distance[groups[:,rows],groups[:,cols]]
    uncovered = distance[groups,:].min(axis=1).max(axis=1)
    chosen = np.lexsort((-np.arange(len(groups)), paired.mean(axis=1), -uncovered, paired.min(axis=1)))[-1]
    ordered = groups[chosen].tolist()
    if size % 2:
        ordered.remove(neutral)
        ordered.insert(count//2, neutral)
    return ordered, dict(info,method="motion_silhouette",motions=len(distances))
