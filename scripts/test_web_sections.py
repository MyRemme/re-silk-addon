"""Regression cases for the independent SDF-clip and swept-hem checks."""
import unittest

import numpy as np

from inspect_web_pose import clipped_faces, intersections, ring_angles


class Sections(unittest.TestCase):
    def setUp(self):
        self.face = np.array([[0., 0., 0.], [2., 0., 0.], [0., 2., 0.]])
        self.t = np.array([[0, 1, 2]])
        self.skin = np.array([[[.2, .2, -1.], [.2, .2, 1.], [.3, .3, 0.]]])

    def test_cut_can_hide_a_real_crossing(self):
        cut = clipped_faces(self.face, self.t, np.array([1., -1., -1.]))
        self.assertEqual(len(cut), 2)
        self.assertEqual(intersections(self.face[self.t], self.skin), 1)
        self.assertEqual(intersections(cut, self.skin), 0)

    def test_cut_can_leave_only_the_crossing_corner(self):
        cut = clipped_faces(self.face, self.t, np.array([-1., 1., 1.]))
        self.assertEqual(len(cut), 1)
        self.assertEqual(intersections(cut, self.skin), 1)
        self.assertEqual(intersections(cut, self.skin + [1., 0., 0.]), 0)

    def test_coplanar_overlapping_boxes_do_not_imply_contact(self):
        face = self.face[self.t]
        self.assertEqual(intersections(face, face + [1.1, 1.1, 0.]), 0)
        self.assertEqual(intersections(face, face + [.9, .9, 0.]), 1)

    def test_self_pairs_ignore_neighbours_and_reversed_duplicates(self):
        points = np.vstack((self.face, self.skin[0], [2., 2., 0.]))
        ids = np.array([[0, 1, 2], [3, 4, 5], [1, 2, 6]])
        self.assertEqual(intersections(points[ids], points[ids], self_faces=ids), 1)

    def test_only_real_neighbors_form_a_turn(self):
        # Two disconnected sweeps. The first is straight, the second doubles back.
        centers = np.array([0., 1., 2., -1., -2., -1.5])
        p = np.zeros((60, 3))
        p[:, 0] = np.repeat(centers, 10)
        t = np.array([[0, 1, 10], [10, 11, 20], [30, 31, 40], [40, 41, 50]])
        _, angles = ring_angles(p, t, np.ones(len(p), dtype=bool))
        np.testing.assert_allclose(angles, [0., 180.])


if __name__ == '__main__':
    unittest.main()
