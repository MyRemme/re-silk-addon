# RE Silk Add-on V2.4.1 (Blender 3.6–5.3+)

**English** | [简体中文](README.md)

[![CI](https://github.com/MyRemme/re-silk-addon/actions/workflows/ci.yml/badge.svg)](https://github.com/MyRemme/re-silk-addon/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/MyRemme/re-silk-addon)](https://github.com/MyRemme/re-silk-addon/releases/latest)
[![Blender 3.6–5.3+](https://img.shields.io/badge/Blender-3.6%E2%80%935.3%2B-orange)](https://www.blender.org/)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)

> **[Download for Blender 4.2–5.x (Extension ZIP)](https://github.com/MyRemme/re-silk-addon/releases/download/v2.4.1/re_silk_addon_v2.4.1_blender4.2_5.x.zip)** · **[Download for Blender 3.6–4.1 (Legacy ZIP)](https://github.com/MyRemme/re-silk-addon/releases/download/v2.4.1/re_silk_addon_v2.4.1_blender3.6_4.1.zip)** · [All Releases](https://github.com/MyRemme/re-silk-addon/releases)

**RE Silk Add-on** is an open-source Blender add-on for procedural hosiery/fabric shading, Geometry Nodes curvature-driven physical strain, periodic harmonic conformal UV parameterization, reversible cutout/tear geometry, and skeletal animation fitting across **Blender 3.6 through 5.3+**.

Designed for character, MMD, Rigify, VRM, Mixamo, and Unreal/FBX production workflows, V2.4.1 ships with **9 physically inspired procedural fabric presets + a principal-curvature ($\kappa_2$) diagnostic heatmap** supporting both **EEVEE Next** (lightweight viewport preview) and **Cycles** (full micro-knit, anisotropic sheen, HDR sparkle, wetness, and tear fidelity), verified across **13 Blender releases (3.6.0–5.3.1)**.

- **Maintainer**: MyRemme
- **Repository**: https://github.com/MyRemme/re-silk-addon
- **Creator Channel (Bilibili)**: https://space.bilibili.com/1746890498

---

## Visual Showcase

> Note: V2.4.1 uses lightweight EEVEE viewport previews for low-memory editing; full micro-knit, fine sparkle, and procedural tear/wetness fidelity are rendered in Cycles CUDA.

<p align="center">
  <b>EEVEE Next · All 9 Procedural Material Presets (Blender 5.2 LTS)</b><br />
  <img src="docs/showcase_v241_eevee_presets.jpg" alt="RE Silk V2.4.1 — All 9 material presets in EEVEE Next" width="94%" />
</p>

<p align="center">
  <b>EEVEE Next · Toe Cutouts / Cuff Styles / Back Seam &amp; Cuban Heel / Wetness / Tears</b><br />
  <img src="docs/showcase_v241_eevee_features.jpg" alt="RE Silk V2.4.1 — Cutouts, cuffs, back seam, wetness, and tear details" width="94%" />
</p>

<p align="center">
  <b>EEVEE Next vs. Cycles GPU · Side-by-Side Material &amp; 3D Overlock Comparison</b><br />
  <img src="docs/showcase_v241_ab.jpg" alt="RE Silk V2.4.1 — EEVEE Next vs Cycles GPU comparison" width="94%" />
</p>

---

## Key Features & Technical Highlights

### 1. Dual-Engine Procedural Shader Library (Shader Builder v2.16.0)
- **9 Production Presets + Diagnostic Heatmap**:
  - *Sheer & Velvet Matte*: `BLACK_60D`, `WHITE_15D`, `WHITE_60D`, `MATTE_FLESH` (15D–100D denier thickness, metric `RE_Metric_UV`, reinforced toe, compression wrinkles, grazing-angle opacity).
  - *Fishnet*: `FISHNET` with pure-Python periodic cotangent/harmonic conformal UV (`RE_Fishnet_UV`) enforcing seamless rear-seam continuity (`ΔU = 1.0, ΔV = 0.0`), twisted multi-strand rope shading, overlapping knots, solid ribbed cuffs, and Small/Medium/Large mesh scales.
  - *Pearlescent*: `PEARL_BLACK`, `PEARL_FLESH` with view-dependent HDR micro-sparkle and optional cross-version compositor Bloom glare.
  - *Gloss / Oil-Sheen*: `OIL_BLACK`, `OIL_FLESH` with dual-lobe anisotropic sheen blending clearcoat highlights with underlying micro-knit normals.
  - *Diagnostic*: `HEATMAP` visualizing principal curvature ($\kappa_2$) driven by Geometry Nodes.
- **Low-Memory Safe Preview & On-Demand Upgrade**: Preserves legacy materials on file open, switches heavy scenes safely to Solid view by default, and supports per-material on-demand upgrades without breaking manually wired output routes.

### 2. Geometry & Topology Algorithms
- **2D Slice-Envelope Mitten Wrapping & Quad-Grid Toe Cap**: Smoothly wraps separated toe meshes with `grid_fill` quad caps, fold-angle-aware backoff, and finite-difference gradient smoothing guarded by BVH self-intersection and skin-clearance rollback.
- **Geometry Nodes Physical Strain Driver**: Records rest reference face area (`RE_丝袜前置记录`) and computes real-time stretch sheerness and compression bunching (`RE_丝袜真实物理应变驱动`).
- **Open-Toe Cutouts & Reversible 3D Overlock Piping (`foot_cutout.py`, `toe_web.py`)**: One-click switching across closed-toe, sandal open-toe, and 2nd–3rd interdigital thong cutouts with metric SDF boundaries, opposite-wall ray clamping, and lossless mesh restoration.
- **Reversible Keyframeable Procedural Tears (`tear_geometry.py`, `mask_paint.py`)**: Local rest-cage cuts without Boolean operators, supporting horizontal ladder runs, heavy rips, custom seeds, keyframeable tear progression (`0 → 1`), and vertex-color mask painting (`RE_Tear_Mask`, `RE_Wet_Mask`).
- **Cuff Styling, Back Seam, Cuban Heel & JSON Preset I/O (`presets_io.py`)**: Ribbed, French lace, and striped cuffs; vertical gradient tint; vintage back seam and Cuban heel; portable JSON preset export/import.

### 3. Cross-Rig Skeletal Fitting & Frame-by-Frame Contact Verification (`mmd_fit.py`, `surface_contact.py`)
- **Multi-Rig Detection**: Automatically recognizes Japanese MMD D-bones (`左/右足D`), standard MMD leg chains, Rigify, Unreal/FBX, VRM, and Mixamo skeletons.
- **Volume-Preserving Knee Smoothing**: Applies `CORRECTIVE_SMOOTH` (`LENGTH_WEIGHTED` + `ORCO`) scoped strictly to the posterior knee crease to prevent self-intersection in deep bends while preserving leg volume.
- **Scale-Adaptive Contact Clearance & Sequence Renderer**: Supports cross-leg contact baking, footwear clearance, static verification snapshots, and frame-by-frame Cycles CUDA / EEVEE sequence rendering with contact diagnostics and persistent-data reuse.

---

## Installation

Download the matching ZIP package (do **not** unzip):

### Blender 4.2 – 5.x (Extension Format)
1. Download [`re_silk_addon_v2.4.1_blender4.2_5.x.zip`](https://github.com/MyRemme/re-silk-addon/releases/download/v2.4.1/re_silk_addon_v2.4.1_blender4.2_5.x.zip).
2. In Blender, open **Edit → Preferences → Get Extensions → `▾` → Install from Disk…** (or drag and drop the `.zip` into the Blender window).
3. Press `N` in the 3D Viewport to open the **RE 丝袜** sidebar panel.

### Blender 3.6 – 4.1 (Legacy Add-on Format)
1. Download [`re_silk_addon_v2.4.1_blender3.6_4.1.zip`](https://github.com/MyRemme/re-silk-addon/releases/download/v2.4.1/re_silk_addon_v2.4.1_blender3.6_4.1.zip).
2. In Blender, open **Edit → Preferences → Add-ons → Install…** and select the `.zip`.
3. Enable **RE 丝袜预设 V2.4.1**, then press `N` in the 3D Viewport to access the panel.

---

## Architecture & Core Modules

All production add-on source lives under [`src/cyrene_silk_oneclick/`](src/cyrene_silk_oneclick/):

| Module | Responsibility |
| :--- | :--- |
| [`__init__.py`](src/cyrene_silk_oneclick/__init__.py) | Add-on registration, N-panel UI, operators, 2D slice-envelope toe wrap, GN strain wiring, and pose refit |
| [`materials.py`](src/cyrene_silk_oneclick/materials.py) | Dual-engine (`EEVEE Next` / `Cycles`) procedural shader builder across 9 presets + heatmap |
| [`foot_cutout.py`](src/cyrene_silk_oneclick/foot_cutout.py) | Anatomical foot anchor detection, metric SDF cutouts, hem arc-length, and 3D piping Geometry Nodes |
| [`toe_web.py`](src/cyrene_silk_oneclick/toe_web.py) | Reversible skin-weighted interdigital forefoot webbing with opposite-wall ray clamping |
| [`surface_contact.py`](src/cyrene_silk_oneclick/surface_contact.py) | Scale-adaptive evaluated surface-contact detection and clearance field (pure-Python testable) |
| [`mmd_fit.py`](src/cyrene_silk_oneclick/mmd_fit.py) | Multi-rig leg detection, reversible clearance, and volume-preserving knee smoothing |
| [`mask_paint.py`](src/cyrene_silk_oneclick/mask_paint.py) | Shared vertex-color mask painting tools for wetness and tear masks |
| [`presets_io.py`](src/cyrene_silk_oneclick/presets_io.py) | Material reset and portable JSON preset library import/export |
| [`tear_geometry.py`](src/cyrene_silk_oneclick/tear_geometry.py) | Reversible local rest-cage tear cuts and keyframeable tear progression (no Booleans) |
| [`fishnet_uv.py`](src/cyrene_silk_oneclick/fishnet_uv.py) | Pure-Python periodic cotangent/harmonic conformal UV solver (`ΔU = 1.0, ΔV = 0.0`) |
| [`shader_layout.py`](src/cyrene_silk_oneclick/shader_layout.py) | Automated node-tree layout and simplification for generated shader groups |
| [`shell_fit.py`](src/cyrene_silk_oneclick/shell_fit.py) | Residual ankle and shoe-seam penetration correction on driven stocking shells |
| [`cycles_gpu52.py`](src/cyrene_silk_oneclick/cycles_gpu52.py) | Scoped Cycles CUDA GPU selection and scene preference restoration |

---

## Development, Testing & Building from Source

### Run Pure-Python Unit Tests (No Blender Required)
Requires Python 3.11+ and `numpy`:

```bash
PYTHONPATH=scripts python -m unittest -v \
  scripts/test_cycles_gpu52.py \
  scripts/test_fishnet_uv.py \
  scripts/test_mmd52_checks.py \
  scripts/test_mmd_surface_fit.py \
  scripts/test_web_sections.py
```

On Windows PowerShell:

```powershell
$env:PYTHONPATH = "scripts"
python -m unittest -v scripts/test_cycles_gpu52.py scripts/test_fishnet_uv.py scripts/test_mmd52_checks.py scripts/test_mmd_surface_fit.py scripts/test_web_sections.py
```

### Build Release Packages from Source
Builds both the Blender 4.2–5.x extension ZIP and the Blender 3.6–4.1 legacy ZIP, validating bundled textures, ZIP CRC integrity, and the 500 KB package budget:

```bash
python scripts/build_release.py --out-dir build/local-release
```

### Local Blender Regression Suites
With local Blender installations (e.g., Blender 3.6–5.3 + CUDA GPU), see:
- [`scripts/check_install.py`](scripts/check_install.py) — automated add-on install, registration, and scene round-trip check
- [`scripts/check_four_models.ps1`](scripts/check_four_models.ps1) — multi-model Cycles CUDA preset, closeup, and tear-sequence verification
- [`scripts/check_dance_versions.ps1`](scripts/check_dance_versions.ps1) — multi-version Blender compatibility & motion regression harness
- Technical notes in [`docs/sequence_validation.md`](docs/sequence_validation.md) and [`docs/tear_realism_implementation.md`](docs/tear_realism_implementation.md)

---

## Contributing, Security & License

- **Contributing**: See [CONTRIBUTING.md](CONTRIBUTING.md) for bug report guidelines, local test instructions, and PR expectations.
- **Security**: See [SECURITY.md](SECURITY.md) for supported versions and vulnerability reporting.
- **License**: Released under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [LICENSE](LICENSE).
