"""Optional nine-way comparison centered on the user's second-round choice."""
from itertools import combinations
import math

import numpy as np

from .styles import ENDPOINTS


def _params(cell):
    return cell.get("params", cell)


def _key(params):
    return tuple(round(float(params[k]), 5) for k in ENDPOINTS)


def _coordinates(params):
    q = np.array([params[k] for k in ENDPOINTS], dtype=float)
    if not np.isfinite(q).all() or np.any(q[4:] <= 0):
        raise ValueError("根梢参数必须是有限数值，质量必须大于零。")
    # Equal distances on the last two axes represent equal mass *ratios*.
    q[4:] = np.log(q[4:] / .2) / math.log(25.)
    return q


def _parameters(point):
    point = np.clip(point, 0., 1.)
    point[4:] = .2 * np.power(25., point[4:])
    return {k: round(float(x), 5) for k, x in zip(ENDPOINTS, point)}


def _radical_inverse(i, base):
    value = 0.
    place = 1. / base
    while i:
        i, digit = divmod(i, base)
        value += digit * place
        place /= base
    return value


def pool(anchor, seen_cells):
    """Keep the anchor exact. Explore nearby changes, reversed gradients and wider combinations."""
    original = _params(anchor)
    center = _coordinates(original)
    seen = {_key(_params(cell)) for cell in seen_cells}
    seen.add(_key(original))
    parameters = [dict(original)]

    def add(point):
        candidate = _parameters(point)
        key = _key(candidate)
        if key not in seen:
            parameters.append(candidate)
            seen.add(key)

    # Step slightly past the second-round box, testing uniform changes and
    # interchanging root/hem emphasis separately for each physical property.
    for offset, amount in ((0, .20), (2, .22), (4, .18)):
        for tip_sign in (1, -1):
            for sign in (-1, 1):
                point = center.copy()
                point[offset:offset+2] += sign * amount * np.array([1., tip_sign])
                add(point)

    # Reverse one, two, or all depth gradients. When an endpoint pair is
    # nearly uniform, establish an actual contrast in that pair instead.
    for mask in (1, 2, 4, 3, 5, 6, 7):
        point = center.copy()
        for axis in range(3):
            if mask & (1 << axis):
                start = 2 * axis
                a, b = center[start:start+2]
                spread = b - a
                if abs(spread) < .20:
                    spread = math.copysign(.20, spread or (-1 if axis == 1 else 1))
                point[start:start+2] = [(a+b+spread)/2, (a+b-spread)/2]
        add(point)

    # Fill the remaining slots with sufficiently distinct joint changes in all
    # six dimensions. Bias a low-discrepancy sequence toward the chosen profile.
    wide = []
    for i in range(1, 129):
        target = np.array([_radical_inverse(i+11*j, b) for j, b in enumerate((2, 3, 5, 7, 11, 13))])
        point = .18*center + .82*(.04+.92*target)
        candidate = _parameters(point)
        if _key(candidate) not in seen:
            wide.append((point, candidate))
    accepted = [_coordinates(p) for p in parameters]
    while len(parameters) < 33 and wide:
        proposals = np.array([point for point, _ in wide])
        separation = np.linalg.norm(proposals[:, None] - np.asarray(accepted), axis=2).min(axis=1)
        index = int(np.argmax(separation))
        point, candidate = wide.pop(index)
        if _key(candidate) not in seen:
            add(point)
            accepted.append(point)
    if len(parameters) != 33:
        raise ValueError("无法凑足 32 个未比较过的候选。")

    cells = []
    for i, params in enumerate(parameters):
        row, col = divmod(i, 6)
        cells.append(dict(id=i, title=f"{chr(65+row)}{col+1}", row=row, col=col, params=params))
    return cells


def _distances(cells, views):
    n = len(cells)
    upper = np.triu_indices(n, 1)
    matrices, motions = [], []
    if views and len(views) != n:
        raise ValueError("动作签名数与候选数不一致。")
    for motion in (views[0] if views else ()):
        rows = [v.get(motion, {}) for v in views]
        vectors = [row.get("signature") for row in rows]
        if any(v is None or not len(v) for v in vectors):
            continue
        if len({len(v) for v in vectors}) != 1:
            raise ValueError("同一动作的候选签名长度不一致。")
        x = np.asarray(vectors, dtype=float)
        if not np.isfinite(x).all():
            raise ValueError("动作签名含有非有限数值。")
        distances = np.sqrt(np.mean((x[:,None,:]-x[None,:,:])**2, axis=2))
        spans = [math.hypot(row.get("high_x",0)-row.get("low_x",0),
                            row.get("high_y",0)-row.get("low_y",0)) for row in rows]
        span = float(np.median(spans))
        if distances.max() > max(1e-7, span*.001):
            scale = max(float(np.median(distances[upper])), span*.015, 1e-7)
            matrices.append(distances / scale)
            motions.append(motion)
    if matrices:
        return np.mean(matrices, axis=0), motions
    coords = np.array([_coordinates(_params(c)) for c in cells])
    return np.sqrt(np.mean((coords[:,None,:]-coords[None,:,:])**2, axis=2)), []


def _representatives(distance, band, count, previous):
    # Exact search *within* the distance band. Balance how well its choices
    # represent all its measurements with separation from each other and earlier bands.
    best, best_score = None, float("inf")
    for combo in combinations(band, count):
        members = list(combo)
        coverage = distance[np.ix_(band, members)].min(axis=1).mean()
        internal = min(distance[a, b] for a, b in combinations(members, 2))
        separation = min(internal, distance[np.ix_(members, previous)].min())
        score = coverage - .30*separation
        if score < best_score:
            best, best_score = members, score
    return best


def select(cells, views):
    """Place the reference at B2, with two close, three middle and three far responses."""
    if len(cells) < 9:
        raise ValueError("第三轮至少需要九个候选。")
    distance, motions = _distances(cells, views)
    ranked = sorted(range(1, len(cells)), key=lambda i: (distance[0, i], i))
    near_end = max(2, round(.30*len(ranked)))
    mid_end = min(len(ranked)-3, max(near_end+3, round(.69*len(ranked))))
    near = _representatives(distance, ranked[:near_end], 2, [0])
    middle = _representatives(distance, ranked[near_end:mid_end], 3, [0]+near)
    far = _representatives(distance, ranked[mid_end:], 3, [0]+near+middle)
    order = [middle[0], middle[1], far[0], near[0], 0, near[1], far[1], middle[2], far[2]]
    labels = ("middle","middle","far","near","anchor","near","far","middle","far")
    grid = {f"{chr(65+i//3)}{i%3+1}": dict(band=labels[i], distance=float(distance[0,j]))
            for i, j in enumerate(order)}
    metadata = dict(tested=len(cells), selected=9, anchor="B2", motions=len(motions), motion_ids=motions,
                    method="motion_silhouette_stratified" if motions else "parameter_distance_stratified",
                    bands=dict(near=2, middle=3, far=3), grid=grid)
    return order, metadata
