"""Validate an MMD replay log without starting Blender or reading any user models."""
import json
import math
from pathlib import Path


def validate_motion(records, rig, frames=range(1, 65)):
    frames = list(frames)
    ordered = [(mode, f) for mode in ('OFF', 'THONG', 'SANDAL') for f in frames]
    if [(row['mode'], row['frame']) for row in records] != ordered:
        raise ValueError("Missing or out-of-order mode/frame samples")
    if rig['ik'] < 4 or rig['active'] < 1 or not rig['constraints']:
        raise ValueError("Missing active PMX leg IK or physics")
    if not any(row['physics_delta'] > 1e-5 for row in rig['frames']):
        raise ValueError("Rigid body simulation did not move")
    edge_count = None
    for row in records:
        frame = row['frame']
        channel = rig['frames'][frame - 1]
        label = f"{rig['model']} / {row['mode']} / {frame}"
        if channel['frame'] != frame or not all(math.isfinite(v) and v < 1 for v in channel['ik_mm']):
            raise ValueError(f"Ankle IK error exceeds tolerance at {label}")
        open_toe = row['mode'] != 'OFF'
        if len(row['contact']) != 1 + int(open_toe) or (open_toe and min(row['hem']) <= 0):
            raise ValueError(f"Missing hem or shoe check at {label}")
        if row['hits'] != [[0, 0], [0, 0]] or any(hit['pairs'] for hit in row['contact']):
            raise ValueError(f"Stocking contact at {label}")
        if row['shoe_skin'] and (set(row['skin_parts']) != {'Down_Nail'} or
                                 row['skin_parts']['Down_Nail'] != row['shoe_skin']):
            raise ValueError(f"Shoe contact with skin at {label}")
        if row['mode'] == 'THONG':
            if edge_count is None:
                edge_count = row['edges']
            if row['edges'] != edge_count or edge_count <= 5:
                raise ValueError(f"Forefoot topology changed at {label}")
            if not all(math.isfinite(r) and r > 0 for r in row['edge_ratio']):
                raise ValueError(f"Collapsed forefoot edge at {label}")
            if 'attachment' in row and (len(row['attachment']) != 2 or
                    any(n < 2 or span <= 12 for n, span in row['attachment'])):
                raise ValueError(f"Detached insert at {label}")


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rig', type=Path)
    parser.add_argument('poses', type=Path)
    args = parser.parse_args()
    validate_motion(json.loads(args.poses.read_text(encoding='utf8')),
                    json.loads(args.rig.read_text(encoding='utf8')))
    print("PASS", args.poses)

