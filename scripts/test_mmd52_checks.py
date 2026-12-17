import unittest
from mmd52_checks import validate_motion


class ReplayChecks(unittest.TestCase):
    def setUp(self):
        self.rig = dict(model='fixture', ik=4, constraints=1, active=1,
                        frames=[dict(frame=1, physics_delta=.003, ik_mm=[.2,.3])])
        self.rows = [dict(mode=mode, frame=1, hits=[[0,0],[0,0]], hem=[8,8],
                          contact=[dict(pairs=0) for _ in range(1 + (mode!='OFF'))],
                          shoe_skin=1, skin_parts={'Down_Nail':1})
                     for mode in ('OFF','THONG','SANDAL')]
        self.rows[1].update(edges=20, edge_ratio=[.9,1,1.1], attachment=[[12,30],[12,30]])

    def check(self):
        validate_motion(self.rows, self.rig, [1])

    def test_nail_seam_is_separate(self):
        self.check()

    def test_contact(self):
        self.rows[1]['contact'][1]['pairs'] = 1
        self.assertRaises(ValueError, self.check)

    def test_skin(self):
        self.rows[2]['hits'][0][0] = 1
        self.assertRaises(ValueError, self.check)

    def test_not_nails(self):
        self.rows[1]['skin_parts'] = {'Down_Metal':1}
        self.assertRaises(ValueError, self.check)

    def test_bad_insert(self):
        self.rows[1]['attachment'][1] = [1,22]
        self.assertRaises(ValueError, self.check)

    def test_invalid_ik(self):
        self.rig['frames'][0]['ik_mm'][1] = float('nan')
        self.assertRaises(ValueError, self.check)

    def test_stopped_physics(self):
        self.rig['frames'][0]['physics_delta'] = 0
        self.assertRaises(ValueError, self.check)

    def test_missing_frame(self):
        self.rows.pop()
        self.assertRaises(ValueError, self.check)

