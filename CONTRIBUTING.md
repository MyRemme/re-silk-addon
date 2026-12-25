# Contributing to RE Silk Add-on

Thank you for your interest in contributing to **RE Silk Add-on** (`MyRemme/re-silk-addon`)! Both English and Chinese issues and pull requests are welcome.

## Ways to Contribute

- **Bug reports**: Report Blender version regressions, shader node issues, UV/cutout artifacts, or rig-fitting edge cases using the [Bug Report](.github/ISSUE_TEMPLATE/bug_report.yml) template.
- **Feature proposals**: Suggest improvements to shader presets, rig support (MMD/Rigify/VRM/Mixamo/UE), English UI localization, or testing tooling via the [Feature Request](.github/ISSUE_TEMPLATE/feature_request.yml) template.
- **Code & tests**: Submit focused pull requests with unit tests and clear reproduction/verification notes.

## Development Workflow

### 1. Prerequisites
- Python 3.11+ with `numpy` (for pure-Python geometry, UV, contact, and backend unit tests)
- Blender 3.6–5.3+ (optional for pure-Python unit tests; required for interactive UI/shader/render verification)

### 2. Run Pure-Python Unit Tests
All changes must pass the Blender-free unit test suite:

```bash
PYTHONPATH=scripts python -m unittest -v \
  scripts/test_cycles_gpu52.py \
  scripts/test_fishnet_uv.py \
  scripts/test_mmd52_checks.py \
  scripts/test_mmd_surface_fit.py \
  scripts/test_web_sections.py
```

### 3. Verify Packaging & Manifest Alignment
Ensure `src/cyrene_silk_oneclick/blender_manifest.toml` and `scripts/build_release.py` remain aligned, and both release ZIPs build within the 500 KB budget:

```bash
python -m compileall -q src scripts
python scripts/build_release.py --out-dir build/local-release
```

### 4. Compatibility & Code Guidelines
- **Blender 3.6 – 5.x compatibility**: Guard Blender 4.x/5.x API differences (e.g., node group `interface` vs. legacy `inputs`/`outputs`, EEVEE Next vs. EEVEE legacy, compositor glare nodes) so Blender 3.6 LTS remains functional.
- **No test-only hardcodes in production modules**: Keep model-specific paths, names, and fixtures out of `src/cyrene_silk_oneclick/` (verified automatically by `scripts/test_mmd_surface_fit.py`).
- **Keep third-party `.blend` models and large binary renders out of Git**: Place local test scenes and reference media under ignored directories (`测试模型/`, `handoff_assets/`, `参考视频/`).
- **Reversible geometry edits**: Cutouts, toe webbing, MMD fit modifiers, and tear geometry must remain cleanly reversible without mutating the user's base skin mesh.

## Pull Request Checklist

1. Branch from `main` with a clear, focused scope.
2. Run `compileall`, the 5 pure-Python unit test suites, and `scripts/build_release.py`.
3. If your change affects shaders, Geometry Nodes, cutouts, or rig fitting, describe which Blender version(s) and render engine(s) (`EEVEE` / `Cycles`) you tested.
4. Keep commits clean and avoid committing generated ZIPs in `releases/` unless preparing an official release.

## License

By contributing to this repository, you agree that your contributions will be licensed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**, matching [LICENSE](LICENSE).
