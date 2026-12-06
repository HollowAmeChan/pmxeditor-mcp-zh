"""Root-to-tip long hair profiles for synchronized motion auditions."""
from ..skirt import styles as shared


# (root, tip) normalized stiffness, damping, then relative mass.
# Include a mobile base with a coherent distal strand, a strong base with
# a free tip, and a spread of settling times and distal loads for each.
# The medium reference occupies the same slot expected by the selector.
PROFILES = (
    (.13, .05, .24, .15, .85, 1.65),
    (.94, .05, .74, .26, 1.35, .42),
    (.43, .20, .94, .90, 1.05, .65),
    (.96, .91, .57, .39,  .74, .53),
    (.23, .72, .54, .39,  .76, 1.42),
    (.55, .30, .31, .15, 1.74,  .46),
    (.67, .38, .72, .62, 1.00,  .75),
    (.89, .53, .92, .66, 1.60,  .52),
    (.38, .77, .17, .90,  .63, 1.76),
    (.85, .14, .93, .18, 2.65,  .27),
    (.70, .83, .56, .83,  .84, 1.32),
    (.34, .84, .61, .51, 1.20, 2.48),
    (.49, .09, .47, .18,  .70, 2.80),
    (.57, .26, .88, .96,  .93, 2.64),
    (.83, .48, .85, .70, 1.71, 2.20),
    (.98, .92, .97, .90, 1.70, 1.22),
)


def candidates(size, parent=None):
    # The local grid perturbs numeric endpoints in exactly the same units.
    cells = shared.candidates(size, parent)
    if parent is None:
        for cell, index in zip(cells, shared.GRIDS[size]):
            cell["params"] = dict(zip(shared.ENDPOINTS, PROFILES[index]))
    return cells


def first_round_pool(size):
    return candidates(4)


def select_first_round(size, cells, views):
    indices, info = shared.select_first_round(size, cells, views)
    if info["method"] == "motion_silhouette":
        info = dict(info, method="long_hair_motion_signature")
    return indices, info
