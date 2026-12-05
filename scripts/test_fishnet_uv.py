"""Exercise the production fishnet parameterization with no Blender dependency."""

import math
from pathlib import Path
from statistics import mean
import sys
import unittest
from array import array


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "cyrene_silk_oneclick"))
from fishnet_uv import solve_periodic_uv


def _tube(rings, sides, pole=None):
    points, angles, heights = [], [], []
    height = 0.0
    for index, (center, radius, angle) in enumerate(rings):
        if index:
            last_center, last_radius, _ = rings[index - 1]
            height += math.dist(center, last_center) / (math.pi * (radius + last_radius))
        for side in range(sides):
            fraction = side / sides
            theta = math.tau * fraction
            rear = radius * math.cos(theta)
            points.append((center[0] - radius * math.sin(theta), center[1] + math.sin(angle) * rear,
                           center[2] - math.cos(angle) * rear))
            angles.append(fraction)
            heights.append(height)
    triangles = []
    for ring in range(len(rings) - 1):
        for side in range(sides):
            lower = ring * sides + side
            next_lower = ring * sides + (side + 1) % sides
            upper, next_upper = lower + sides, next_lower + sides
            triangles.extend(((lower, next_lower, next_upper), (lower, next_upper, upper)))
    seam = list(range((len(rings) - 1) * sides, -1, -sides))
    pole_index = None
    if pole is not None:
        pole_index = len(points)
        points.append(pole)
        angles.append(0.0)
        heights.append(-math.dist(pole, rings[0][0]) / (math.tau * rings[0][1]))
        triangles.extend(((side + 1) % sides, side, pole_index) for side in range(sides))
        seam.append(pole_index)
    return points, triangles, seam, angles, heights, pole_index


def _gradient_norm(points, values):
    first, second, third = points
    edge_a = tuple(end - start for start, end in zip(first, second))
    edge_b = tuple(end - start for start, end in zip(first, third))
    aa = sum(value ** 2 for value in edge_a)
    bb = sum(value ** 2 for value in edge_b)
    ab = sum(left * right for left, right in zip(edge_a, edge_b))
    delta_a, delta_b = values[1] - values[0], values[2] - values[0]
    return math.sqrt((bb * delta_a ** 2 - 2.0 * ab * delta_a * delta_b + aa * delta_b ** 2) / (aa * bb - ab ** 2))


class FishnetUVTest(unittest.TestCase):
    def verify_chart(self, name, rings, sides, shaft_start, pole=None, mirrored=False):
        points, triangles, seam, angles, heights, pole_index = _tube(rings, sides, pole)
        if mirrored:
            angles = [(-angle) % 1.0 for angle in angles]
        corners = solve_periodic_uv(points, triangles, seam, angles, heights,
                                    pole_index if pole_index is not None else 0, pole_index)
        stored = [set() for _ in points]
        ratios = []
        for triangle, uv in zip(triangles, corners):
            for index, pair in zip(triangle, uv):
                stored[index].add(tuple(array('f', pair)))
            if pole_index is not None and pole_index in triangle:
                tip = triangle.index(pole_index)
                flank = [angle for index, (angle, _) in zip(triangle, uv) if index != pole_index]
                self.assertAlmostEqual(uv[tip][0], mean(flank), places=12)
            if min(triangle) >= shaft_start * sides and pole_index not in triangle:
                coords = [points[index] for index in triangle]
                angle, height = zip(*uv)
                ratios.append(_gradient_norm(coords, height) / _gradient_norm(coords, angle))
        for index in seam:
            if index == pole_index:
                continue
            left, right = sorted(stored[index])
            self.assertEqual(right[0] - left[0], 1.0)
            self.assertEqual(right[1] - left[1], 0.0)
        for side in range(sides):
            vertical = [next(iter(stored[ring * sides + side]))[1] for ring in range(shaft_start, len(rings))]
            self.assertTrue(all(upper > lower for lower, upper in zip(vertical, vertical[1:])))
        if pole_index is not None:
            tip_height = next(iter(stored[pole_index]))[1]
            self.assertGreater(mean(next(iter(uv))[1] for uv in stored[:sides]), tip_height)
        chord_ratio = math.sin(math.pi / sides) / (math.pi / sides)
        self.assertLess(abs(mean(ratios) - chord_ratio), 0.02)
        self.assertLess(max(abs(ratio - 1.0) for ratio in ratios), 0.12)
        print(f"{name}: stored seam dU=1.0, dV=0.0; shaft |grad v|/|grad u| "
              f"mean={mean(ratios):.6f}, range={min(ratios):.6f}..{max(ratios):.6f}")

    def test_cylinder(self):
        rings = [((0.0, 0.0, index / 12), 1.0, math.pi / 2.0) for index in range(13)]
        self.verify_chart("Unit cylinder", rings, 32, 0)

    def test_taper(self):
        rings = [((0.0, 0.0, index / 18), 0.035 + index * 0.003, math.pi / 2.0) for index in range(19)]
        self.verify_chart("Tapered cone", rings, 24, 0, mirrored=True)

    def test_closed_sock(self):
        rings = [((0.0, -0.19, 0.045), 0.012, 0.0), ((0.0, -0.17, 0.045), 0.029, 0.0),
                 ((0.0, -0.12, 0.045), 0.033, 0.0)]
        for index in range(5):
            angle = math.pi * index / 8.0
            rings.append(((0.0, -0.07 + 0.07 * math.sin(angle), 0.115 - 0.07 * math.cos(angle)), 0.033, angle))
        for index in range(1, 18):
            rings.append(((0.0, 0.0, 0.115 + index * 0.044), 0.033 + index * 0.0025, math.pi / 2.0))
        self.verify_chart("Closed sock", rings, 24, 13, pole=(0.0, -0.199, 0.042))


if __name__ == "__main__":
    unittest.main()
