"""Pure-Python unit tests for surface_contact, mmd_fit hygiene, and foot_cutout hygiene."""
import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "cyrene_silk_oneclick"


def _load_surface_contact():
    spec = importlib.util.spec_from_file_location("surface_contact_test", SRC / "surface_contact.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SurfaceContactUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sc = _load_surface_contact()

    def test_field_radii_scale_proportional(self):
        for s in (0.5, 1.0, 1.8, 10.0):
            inner, outer = self.sc.field_radii(s)
            self.assertAlmostEqual(inner, self.sc.CONTACT_INNER_RATIO * s, places=7)
            self.assertAlmostEqual(outer, self.sc.CONTACT_OUTER_RATIO * s, places=7)
            self.assertGreater(outer - inner, 0.5 * s)

    def test_crossing_weights_scale_invariant_and_smooth(self):
        fracs = np.linspace(0.0, 1.0, 21)
        w1 = self.sc.crossing_weights(fracs * 1.0, 1.0)
        w10 = self.sc.crossing_weights(fracs * 10.0, 10.0)
        w05 = self.sc.crossing_weights(fracs * 0.5, 0.5)
        np.testing.assert_allclose(w1, w10, atol=1e-7)
        np.testing.assert_allclose(w1, w05, atol=1e-7)
        self.assertEqual(w1[0], 1.0)
        self.assertEqual(w1[-1], 0.0)
        # Monotonically non-increasing
        self.assertTrue(np.all(np.diff(w1) <= 1e-12))

    def test_classify_empty_and_mixed_shoes(self):
        empty = {"wt": np.zeros((0, 3), "i"), "wm": np.zeros(0, "i"), "wnames": np.asarray([""])}
        nails, shoes = self.sc.classify(empty)
        self.assertEqual(len(nails), 0)
        self.assertEqual(len(shoes), 0)

        mixed = {
            "wt": np.array([[0, 1, 2], [2, 3, 4], [4, 5, 6]], dtype="i"),
            "wm": np.array([0, 1, 2], dtype="i"),
            "wnames": np.asarray(["Down_Nail", "Leather_Shoe", "趾甲_01"]),
        }
        nails, shoes = self.sc.classify(mixed)
        self.assertEqual(len(nails), 2)
        self.assertEqual(len(shoes), 1)

    def test_visible_clips_boundary_for_sandal_or_thong(self):
        p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype="f")
        t = np.array([[0, 1, 2]], dtype="i")
        d = {
            "s": p,
            "st": t,
            "pipe": np.array([False, False, False]),
            "sdf": np.array([-0.01, 0.01, -0.01], dtype="f"),
        }
        vp, keep, pipes, edges = self.sc.visible(d)
        self.assertEqual(len(pipes), 0)
        self.assertEqual(len(edges), 2)
        self.assertEqual(len(keep), 2)
        self.assertEqual(len(vp), 5)

    def test_cut_motion_survives_reclipping(self):
        p = np.zeros((3, 3), dtype='f')
        sdf = np.array([-.001, .003, -.001], dtype='f')
        delta = np.array([[0., .0004, 0.]], dtype='f')
        self.sc._project_cut_corrections(p, sdf, [(0, 1)], delta)
        np.testing.assert_allclose(.7*p[0] + .3*p[1], delta[0], atol=1e-9)
        np.testing.assert_array_equal(p[2], 0.)
        expected = p.copy()
        p[:] = 0
        self.sc._project_cut_corrections(p, sdf, [(0, 1), (1, 0)], np.repeat(delta, 2, axis=0))
        np.testing.assert_allclose(p, expected, atol=1e-9)

    def test_normalize_group_handles_none_single_and_list(self):
        obj1 = NS(data=object())
        obj2 = NS(data=object())
        self.assertEqual(self.sc._normalize_group(None), [])
        self.assertEqual(self.sc._normalize_group(obj1), [obj1])
        self.assertEqual(self.sc._normalize_group([obj1, None, obj2]), [obj1, obj2])


class AddonSourceHygieneTests(unittest.TestCase):
    def test_no_test_only_hardcodes_in_production_modules(self):
        mmd_src = (SRC / "mmd_fit.py").read_text(encoding="utf-8")
        self.assertNotIn("bind_rigid_heel_copy", mmd_src)
        self.assertNotIn("高跟鞋", mmd_src)

        fc_src = (SRC / "foot_cutout.py").read_text(encoding="utf-8")
        self.assertNotIn('"000_Body"', fc_src)
        self.assertNotIn("'000_Body'", fc_src)

    def test_mmd_fit_operators_define_poll(self):
        tree = ast.parse((SRC / "mmd_fit.py").read_text(encoding="utf-8"))
        ops = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name.startswith("CYRENE_SILK_OT_"):
                methods = {item.name for item in node.body if isinstance(item, ast.FunctionDef)}
                ops[node.name] = methods
        expected = {
            "CYRENE_SILK_OT_mmd_fit",
            "CYRENE_SILK_OT_bake_contacts",
            "CYRENE_SILK_OT_fit_snapshot",
            "CYRENE_SILK_OT_render_fit_sequence",
        }
        self.assertTrue(expected.issubset(ops.keys()))
        for name in expected:
            self.assertIn("poll", ops[name], f"{name} missing poll()")

    def test_knee_chain_supports_standard_mmd_and_rigify(self):
        src = (SRC / "mmd_fit.py").read_text(encoding="utf-8")
        ns = {}
        tree = ast.parse(src)
        keep = [n for n in tree.body if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_KNEE_CHAINS" for t in n.targets
        ) or (isinstance(n, ast.FunctionDef) and n.name == "find_knee_chain")]
        exec(compile(ast.Module(body=keep, type_ignores=[]), "mmd_fit", "exec"), ns)
        find = ns["find_knee_chain"]

        for bone_names in (
            ("左足D", "左ひざD", "左足首D"),
            ("左足", "左ひざ", "左足首"),
            ("thigh.L", "shin.L", "foot.L"),
            ("J_Bip_L_UpperLeg", "J_Bip_L_LowerLeg", "J_Bip_L_Foot"),
        ):
            rig = NS(data=NS(bones={n: NS(name=n) for n in bone_names}))
            found = find(rig, "左")
            self.assertIsNotNone(found, bone_names)
            self.assertEqual([b.name for b in found], list(bone_names))

        empty_rig = NS(data=NS(bones={}))
        self.assertIsNone(find(empty_rig, "左"))


if __name__ == "__main__":
    unittest.main()
