"""PMX round-trip regression for reduced long-hair chains with a real fork."""
from copy import deepcopy
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import sparse
from pmx_physics.backends.skirt.rigging import _write, load_pmx


def main():
    with TemporaryDirectory(prefix="pmx-sparse-branch-") as directory:
        root = Path(directory)
        seed = fixture(root)
        model = load_pmx(seed)
        # Both a second full-width strand and a very different light card grow
        # from head 2. The two-station trunk spans heads 1 and 2 with one body.
        model.bones[4].parent = model.bones[7].parent = 2
        for i in range(7, 10):
            model.bones[i].location = (1. + (i - 7)*.13, 9., .35)
            model.bones[i].displayConnection = (.13, 0., 0.)
        link = deepcopy(model.joints[0])
        link.name = "retained accessory pivot"
        link.src_rigid, link.dest_rigid = 13, 2
        link.location = (.8, 9.3, .1)
        model.joints.append(link)
        source = root / "source.pmx"
        _write(model, source, seed)
        original = load_pmx(source)
        # Deliberately supply child before parent to exercise the forest order.
        chains = [[4, 5, 6], [1, 2, 3]]
        options = {"main_segments": 2, "card_segments": 1}
        params = {"mass_root": 2., "mass_tip": .5, "damping_root": .4, "damping_tip": .9,
                  "stiffness_root": .8, "stiffness_tip": .1}
        output = root / "fit.pmx"
        report = sparse.build_model(source, output, chains, options, params)
        fitted = load_pmx(output)
        assert [(b.parent, b.name, b.location) for b in fitted.bones] == [
            (b.parent, b.name, b.location) for b in original.bones]
        assert original.faces == fitted.faces and skin(original) == skin(fitted)
        assert [v.co for v in original.vertices] == [v.co for v in fitted.vertices]
        assert report["segments"] == [2, 2] and report["repaired_trim_rigids"] == 1
        assert report["band_joints"] == 0
        branch, trunk, card = report["stations"]
        parent, continuation = trunk
        assert parent["covered_bones"] == [1, 2]
        assert card[0]["covered_bones"] == [7, 8, 9]
        children = [continuation, branch[0], card[0]]
        ids = {r["rigid"] for r in children}
        assert all(r["parent_rigid"] == parent["rigid"] for r in children)
        assert any(set(g["rigids"]) == ids for g in report["sibling_mass_groups"])
        assert len({fitted.rigids[i].mass for i in ids}) == 1
        assert len({round(r["mass_raw"], 5) for r in children}) == 3
        for rows in report["stations"]:
            for r in rows:
                assert math.isclose(r["mass"], fitted.rigids[r["rigid"]].mass, rel_tol=1e-6)
        assert branch[1]["mass"] == branch[1]["mass_raw"]  # no fork among its siblings
        connected = [j for j in fitted.joints if j.src_rigid == parent["rigid"] and j.dest_rigid in ids]
        assert len(connected) == 3
        for j in connected:
            bone = fitted.rigids[j.dest_rigid].bone
            assert j.location == original.bones[bone].location
        retained = next(j for j in fitted.joints if j.name == link.name)
        assert retained.location == original.joints[-1].location
        assert fitted.rigids[retained.src_rigid].bone == 10
        assert retained.dest_rigid == parent["rigid"]
        assert report["reattached_external_joints"] == 1

        # The tool previews the exact same original bone indices after crop.
        template, audition = root / "template.pmx", root / "audition.pmx"
        updated = sparse.prepare_preview(source, template, chains, options)
        probe = sparse.build_preview(template, audition, chains, updated, params)
        assert [[(s["bone"], s["depth"]) for s in p] for p in probe["stations"]] == [
            [(s["bone"], s["depth"]) for s in p] for p in report["stations"]]
        fine = sparse.build_model(source, root / "fine.pmx", chains,
                                  dict(options, main_segments=3, card_segments=3), params)
        fine_depth = {s["bone"]: s["depth"] for p in fine["stations"] for s in p}
        assert all(s["depth"] == fine_depth[s["bone"]] for p in report["stations"] for s in p)
    print("Sparse hair round-trip, branch pivots, equal sibling masses and untouched skin passed")


if __name__ == "__main__":
    main()
