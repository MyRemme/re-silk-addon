"""Independent NumPy check of the evaluated snapshots written by check_web_pose.py.

Run with Python and a pose directory. Clip triangles at the shader's zero
contour, test the complete visible surface against both walls and measure
changes in the direction of the physical hem. Distances are in world mm.
"""
import json
import sys
from pathlib import Path

import numpy as np


def clipped_faces(p, faces, d):
    """Triangulate the negative half of each cut face with linear SDF interpolation."""
    inside = d[faces] < 0
    result = [p[faces[inside.all(1)]]]
    cut = faces[inside.any(1) & ~inside.all(1)]
    if len(cut):
        boundary = []
        for face in cut:
            poly = []
            for i, j in zip(face, face[[1, 2, 0]]):
                if d[i] < 0:
                    poly.append(p[i])
                if (d[i] < 0) != (d[j] < 0):
                    poly.append(p[i] + (p[j] - p[i]) * (float(d[i]) / (float(d[i]) - d[j])))
            for i in range(1, len(poly) - 1):
                boundary.append([poly[0], poly[i], poly[i + 1]])
        result.append(np.asarray(boundary))
    return np.concatenate(result)


def dot(a, b):
    return (a * b).sum(-1)


def intersections(faces, skin, *, self_faces=None):
    """Separating-axis test on non-degenerate triangles with overlapping boxes."""
    lo, hi = skin.min(1), skin.max(1)
    count = 0
    for start in range(0, len(faces), 256):
        batch = faces[start:start + 256]
        i, j = np.where(((batch.max(1)[:, None] >= lo) & (batch.min(1)[:, None] <= hi)).all(2))
        if self_faces is not None:
            # Count each non-adjacent self-intersection once. Neighbouring
            # triangles sharing a legal vertex or edge are not penetrations.
            separate = (i + start < j) & ~(
                self_faces[i + start, :, None] == self_faces[j, None, :]
            ).any(axis=(1, 2))
            i, j = i[separate], j[separate]
        if not len(i):
            continue
        a, b = batch[i], skin[j]
        e, f = np.roll(a, -1, axis=1) - a, np.roll(b, -1, axis=1) - b
        n, m = np.cross(e[:, 0], e[:, 1]), np.cross(f[:, 0], f[:, 1])
        overlap = (dot(n, n) > 0) & (dot(m, m) > 0)
        axes = [n, m] + [np.cross(e[:, u], f[:, v]) for u in range(3) for v in range(3)]
        # In-plane normals are needed for coplanar triangles.
        axes.extend(np.cross(normal, edges[:, k]) for normal, edges in ((n, e), (m, f)) for k in range(3))
        for axis in axes:
            pa, pb = dot(a, axis[:, None]), dot(b, axis[:, None])
            overlap &= (pa.min(1) <= pb.max(1)) & (pb.min(1) <= pa.max(1))
        count += int(overlap.sum())
    return count


def ring_angles(p, t, pipe):
    rings = np.flatnonzero(pipe).reshape(-1, 10)
    ids = np.full(len(p), -1, dtype=np.int32)
    ids[rings] = np.arange(len(rings))[:, None]
    centers = p[rings].mean(1)
    # Never compare the last ring of one spline with the first of another.
    faces = ids[t[pipe[t].all(1)]]
    neighbors = [set() for _ in centers]
    for i, j in np.unique(np.stack((faces.min(1), faces.max(1)), 1), axis=0):
        if i != j:
            neighbors[i].add(j)
            neighbors[j].add(i)
    a, b, c = np.array([(min(v), i, max(v)) for i, v in enumerate(neighbors) if len(v) == 2]).T
    before, after = centers[b] - centers[a], centers[c] - centers[b]
    turn = np.arctan2(np.linalg.norm(np.cross(before, after), axis=1), dot(before, after))
    return centers[b], np.degrees(turn)


def inspect(path):
    with np.load(path) as data:
        p, t, pipe, d = (data[k] for k in ('p', 't', 'piping', 'd'))
        skin, bt, rest = (data[k] for k in ('bp', 'bt', 'rest'))
    p, skin = p.astype(np.float64), skin.astype(np.float64)
    centers, angles = ring_angles(p, t, pipe)
    x, y, z = rest[bt].mean(1).T * 1000
    t = t[pipe[t].any(1) | (d[t] < 0).any(1)]
    lo, hi = p[t].min(1), p[t].max(1)
    for sign, side in [(1, 'L'), (-1, 'R')]:
        roi = (abs(x * sign - 73.0) < 8) & (y > -78) & (y < -52) & (z < 46)
        patch = skin[bt[roi]]
        low, high = patch.min((0, 1)), patch.max((0, 1))
        near = t[((hi >= low) & (lo <= high)).all(1)]
        local = np.flatnonzero(((centers >= low) & (centers <= high)).all(1))
        assert len(local) and pipe[near].any() and not pipe[near].all()
        worst = local[np.argmax(angles[local])]
        cloth = clipped_faces(p, near[~pipe[near].any(1)], d)
        yield dict(pose=path.stem, side=side,
                   skin_self_pairs=intersections(patch, patch, self_faces=bt[roi]),
                   clipped_hits=intersections(cloth, patch),
                   pipe_hits=intersections(p[near[pipe[near].all(1)]], patch),
                   turns_over_90=int((angles[local] > 90).sum()), max_turn_deg=float(angles[worst]),
                   worst_turn_mm=centers[worst].tolist())


def run(folder):
    cases = [row for path in sorted(folder.glob('*.npz')) for row in inspect(path)]
    assert len(cases) == 18, 'Expected 3 animation and 6 controlled poses, both feet'
    report = dict(scope='V32 THONG, interpolated SDF < 0, second web. Turns measured in the posed web box.',
                  cases=cases)
    (folder / 'sections.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    for name in ('skin_self_pairs', 'clipped_hits', 'pipe_hits', 'turns_over_90'):
        print(name, sum(row[name] for row in cases))
    assert not any(row['clipped_hits'] or row['pipe_hits'] for row in cases), 'Skin intersections detected'


if __name__ == '__main__':
    run(Path(sys.argv[1]))
