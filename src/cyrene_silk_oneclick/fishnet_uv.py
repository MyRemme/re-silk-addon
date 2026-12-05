"""Periodic cotangent UV solve on a triangulated leg cut from cuff to foot."""

import math
from collections import defaultdict


def _edge(first, second):
    return min(first, second), max(first, second)


def _seam_offsets(triangles, seam, pole, initial_u):
    """Flood each seam corner fan from the winding of its directed seam edge."""
    edge_faces = defaultdict(list)
    directed_faces = defaultdict(list)
    for face, triangle in enumerate(triangles):
        for first, second in zip(triangle, (*triangle[1:], triangle[0])):
            edge_faces[_edge(first, second)].append(face)
            directed_faces[first, second].append(face)
    seam_edges = {_edge(first, second) for first, second in zip(seam, seam[1:])}
    sides = {}
    queue = []
    for first, second in zip(seam, seam[1:]):
        for direction, offset in (((first, second), 0), ((second, first), 1)):
            faces = directed_faces[direction]
            if len(faces) != 1:
                raise ValueError("Fishnet seam must cross manifold, consistently wound edges")
            queue.extend((faces[0], vertex, offset) for vertex in direction if vertex != pole)
    for face, vertex, offset in queue:
        key = face, vertex
        if key in sides:
            if sides[key] != offset:
                raise ValueError("Fishnet seam sides meet away from the toe pole")
            continue
        sides[key] = offset
        for other in triangles[face]:
            if other == vertex:
                continue
            edge = _edge(vertex, other)
            if edge not in seam_edges:
                queue.extend((neighbor, vertex, offset) for neighbor in edge_faces[edge] if neighbor != face)

    paired = set(seam) - {pole}
    orientation = sum((1 - 2 * offset) * (0.5 - initial_u[other])
                      for (face, _), offset in sides.items() for other in triangles[face]
                      if other not in paired and other != pole)
    flip = int(orientation < 0.0)
    return [tuple(sides[face, vertex] ^ flip if vertex in paired else 0 for vertex in triangle)
            for face, triangle in enumerate(triangles)]


def _subtract(first, second):
    return tuple(left - right for left, right in zip(first, second))


def _dot(first, second):
    return sum(left * right for left, right in zip(first, second))


def _double_area(first, second):
    return math.hypot(first[1] * second[2] - first[2] * second[1],
                      first[2] * second[0] - first[0] * second[2],
                      first[0] * second[1] - first[1] * second[0])


def _cotangent_edges(points, triangles, offsets):
    weights = defaultdict(float)
    for triangle, branch in zip(triangles, offsets):
        coordinates = [points[index] for index in triangle]
        corners = list(zip(triangle, branch))
        area = _double_area(_subtract(coordinates[1], coordinates[0]), _subtract(coordinates[2], coordinates[0]))
        for opposite, first, second in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            cotangent = 0.0
            if area > 1e-20:
                left = _subtract(coordinates[first], coordinates[opposite])
                right = _subtract(coordinates[second], coordinates[opposite])
                cotangent = max(-1e3, min(1e3, _dot(left, right) / area))
            weights[_edge(corners[first], corners[second])] += 0.5 * cotangent
    return [(first, second, max(1e-4, weight)) for (first, second), weight in weights.items()]


def _add_weight(neighbors, first, second, weight):
    neighbors[first][second] += weight
    neighbors[second][first] += weight


def _solve_laplacian(neighbors, rhs, values, pinned, sweeps):
    """Warm start with symmetric SOR, then reduce the long-wavelength residual with PCG."""
    rows = [tuple(row.items()) for row in neighbors]
    diagonal = [sum(row.values()) for row in neighbors]
    free = [index for index in range(len(values)) if index not in pinned and diagonal[index] > 0.0]
    inverse = [1.0 / weight if weight else 0.0 for weight in diagonal]
    orders = (free, free[::-1])
    for _ in range(sweeps):
        change = 0.0
        for order in orders:
            for index in order:
                average = (rhs[index] + sum(weight * values[other] for other, weight in rows[index])) * inverse[index]
                step = 1.55 * (average - values[index])
                values[index] += step
                change = max(change, abs(step))
        if change < 1e-9:
            return

    residual = [0.0] * len(values)
    direction = residual.copy()
    product = residual.copy()
    for index in free:
        residual[index] = (rhs[index] - diagonal[index] * values[index]
                           + sum(weight * values[other] for other, weight in rows[index]))
        direction[index] = residual[index] * inverse[index]
    energy = sum(residual[index] * direction[index] for index in free)
    for _ in range(min(len(free), 1000)):
        if energy < 1e-19:
            break
        for index in free:
            product[index] = (diagonal[index] * direction[index]
                              - sum(weight * direction[other] for other, weight in rows[index]))
        denominator = sum(direction[index] * product[index] for index in free)
        if denominator <= 0.0:
            break
        step = energy / denominator
        for index in free:
            values[index] += step * direction[index]
            residual[index] -= step * product[index]
        updated = sum(residual[index] ** 2 * inverse[index] for index in free)
        beta = updated / energy
        for index in free:
            direction[index] = residual[index] * inverse[index] + beta * direction[index]
        energy = updated


def solve_periodic_uv(points, triangles, seam, initial_u, initial_v, bottom, pole=None):
    """Return per-triangle corner UVs with a one-period U jump and shared V."""
    if len(seam) < 2 or len(set(seam)) != len(seam):
        raise ValueError("Fishnet seam must be a single vertex chain")
    offsets = _seam_offsets(triangles, seam, pole, initial_u)
    weights = _cotangent_edges(points, triangles, offsets)
    circumferential = [defaultdict(float) for _ in points]
    vertical = [defaultdict(float) for _ in points]
    u_rhs = [0.0] * len(points)
    for (first, left_branch), (second, right_branch), weight in weights:
        _add_weight(vertical, first, second, weight)
        if pole in (first, second):
            continue
        _add_weight(circumferential, first, second, weight)
        jump = weight * (right_branch - left_branch)
        u_rhs[first] += jump
        u_rhs[second] -= jump
    u_values = list(initial_u)
    for index in seam:
        u_values[index] = 0.0
    anchor = seam[min(len(seam) // 2, len(seam) - 1 - int(pole is not None))]
    _solve_laplacian(circumferential, u_rhs, u_values, {anchor, pole}, 96)
    for index in seam:
        if index != pole:
            value = u_values[index]
            exponent = math.frexp(max(abs(value), abs(value + 1.0)))[1] - 24
            u_values[index] = math.ldexp(round(math.ldexp(value, -exponent)), exponent)

    unwrapped = []
    v_rhs = [0.0] * len(points)
    up_flux = 0.0
    for triangle, branch in zip(triangles, offsets):
        angles = [u_values[index] + offset for index, offset in zip(triangle, branch)]
        if pole in triangle:
            angles[triangle.index(pole)] = 0.5 * sum(angle for index, angle in zip(triangle, angles) if index != pole)
        unwrapped.append(angles)
        first, second, third = triangle
        left, middle, right = angles
        up_flux += (left * (points[second][2] - points[third][2])
                    + middle * (points[third][2] - points[first][2])
                    + right * (points[first][2] - points[second][2]))
        v_rhs[first] += 0.5 * (right - middle)
        v_rhs[second] += 0.5 * (left - right)
        v_rhs[third] += 0.5 * (middle - left)
    if up_flux < 0.0:
        v_rhs = [-value for value in v_rhs]
    v_values = [value - initial_v[bottom] for value in initial_v]
    _solve_laplacian(vertical, v_rhs, v_values, {bottom}, 128)
    return [tuple((angle, v_values[index]) for index, angle in zip(triangle, angles))
            for triangle, angles in zip(triangles, unwrapped)]
