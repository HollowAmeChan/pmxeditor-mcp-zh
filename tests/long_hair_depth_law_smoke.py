"""Check that swing, depth-guided return, and capsule radius are independent in the written PMX."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from long_hair_independent_smoke import fixture, skin
from pmx_physics.backends.long_hair import depth_law
from pmx_physics.backends.skirt.rigging import load_pmx


def main():
    base = dict(stiffness_root=.54, stiffness_tip=.35, damping_root=.63, damping_tip=.81,
                mass_root=1.05, mass_tip=.78)
    options = dict(main_segments=3, card_segments=3, radius_ratio=.16, base_params=base, lift_support=True)
    params = dict(max_angle=36., restore_rate=5., limit_kind=0, restore_kind=0)
    with TemporaryDirectory(prefix="pmx-depth-law-test-") as staging:
        folder = Path(staging)
        source = fixture(folder)
        ref = load_pmx(source)
        chains = [[1,2,3], [4,5,6]]

        def build(name, args, opts=options, selection=chains):
            out = folder / (name + ".pmx")
            report = depth_law.build_model(source, out, selection, opts, args)
            model = load_pmx(out)
            assert skin(model) == skin(ref) and model.faces == ref.faces
            assert [b.parent for b in model.bones] == [b.parent for b in ref.bones]
            assert not report["lift_guides"]
            return model, report

        off, r0 = build("off", params)
        constant, r1 = build("constant", dict(params, limit_kind=1))
        limits, r2 = build("limits", dict(params, limit_kind=2))
        all_guides, r3 = build("constant-rate", dict(params, limit_kind=2, restore_kind=1))
        guided, r4 = build("depth-rate", dict(params, limit_kind=2, restore_kind=2))
        assert r0["rest_guides"] == r1["rest_guides"] == r2["rest_guides"] == 0
        n = sum(map(len,r0["stations"]))
        assert r3["rest_guides"] == n and 0 < r4["rest_guides"] <= n
        joint_tables = [{j.name:j for j in m.joints} for m in (off,constant,limits,all_guides,guided)]
        for path in r2["stations"]:
            for row in path:
                i=row["rigid"]
                prefix, label = off.rigids[i].name.rsplit(":",1)
                longitudinal = prefix+":J"+label
                js = [table[longitudinal] for table in joint_tables]
                rb = off.rigids[i]
                assert rb.mode==2 and rb.collision_group_mask==0
                assert math.isclose(rb.size[0]/(rb.size[1]+2*rb.size[0]), .16, rel_tol=1e-6)
                for m in (constant, limits, all_guides, guided):
                    assert (m.rigids[i].size,m.rigids[i].mass)==(rb.size,rb.mass)
                assert all(not any(j.spring_rotation_constant) for j in js)
                assert len({(j.minimum_rotation[1],j.maximum_rotation[1]) for j in js})==1
                assert js[0].minimum_rotation[0]>js[0].maximum_rotation[0]
                assert math.isclose(math.degrees(js[1].maximum_rotation[0]),5.4,abs_tol=1e-6)
                assert all(js[2].maximum_rotation==j.maximum_rotation and js[2].minimum_rotation==j.minimum_rotation
                           for j in js[3:])
                if row["swing_free"]:
                    assert js[2].minimum_rotation[0]>js[2].maximum_rotation[0]
                else:
                    assert math.isclose(math.degrees(js[2].maximum_rotation[0]), row["swing_degrees"],abs_tol=1e-4)
                for kind, table in ((1,joint_tables[3]), (2,joint_tables[4])):
                    gain = 1. if kind == 1 else 1. - row["constraint_depth"]
                    guide = table.get(prefix+":Rest"+label)
                    if gain == 0.:
                        assert guide is None
                    else:
                        assert all(math.isclose(k, rb.mass * 25. * gain, rel_tol=1e-5) for k in guide.spring_constant)
                        assert not any(guide.spring_rotation_constant)
                        assert off.rigids[guide.src_rigid].mode==0
        assert any(r["swing_free"] for p in r2["stations"] for r in p)
        plain, rp = build("plain", dict(params,limit_kind=2),
                          dict(options,angle_curve=[[0.,0.],[1.,1.]]), [chains[1]])
        assert rp["repaired_trim_chains"]==0
        for row in rp["stations"][0]:
            assert math.isclose(row["swing_degrees"], 36. * row["constraint_depth"])
            assert not row["swing_free"]
        other, rr = build("radius", params, dict(options,radius_ratio=.3))
        for path in rr["stations"]:
            for row in path:
                i=row["rigid"]
                a,b=other.rigids[i],off.rigids[i]
                assert a.mass==b.mass and a.location==b.location
                assert a.size[0]>b.size[0] and math.isclose(a.size[1]+2*a.size[0],b.size[1]+2*b.size[0],rel_tol=1e-6)
        for points in ([(0,1),(.5,.3)],[(0,1),(1,"free")],[(0,0),(.5,2),(1,1)]):
            try:
                depth_law.validate_curve(points)
            except ValueError:
                pass
            else:
                raise AssertionError(points)
    print("Depth law PMX round-trip, independent controls, free limits, shape and single-strand fit passed")


if __name__ == "__main__":
    main()
