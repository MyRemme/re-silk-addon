## Summary

<!-- Describe what this pull request changes and why. -->

## Type of Change

- [ ] Bug fix
- [ ] New feature / enhancement
- [ ] Shader / Geometry Nodes update
- [ ] Compatibility fix (Blender 3.6–5.x)
- [ ] Documentation / CI / tooling

## Verification

- [ ] `python -m compileall -q src scripts` passes
- [ ] Pure-Python unit tests pass (`PYTHONPATH=scripts python -m unittest -v scripts/test_cycles_gpu52.py scripts/test_fishnet_uv.py scripts/test_mmd52_checks.py scripts/test_mmd_surface_fit.py scripts/test_web_sections.py`)
- [ ] `python scripts/build_release.py --out-dir ...` builds both ZIPs cleanly
- [ ] Tested in Blender (list version(s) and engine(s) below if applicable)

**Tested Blender Version(s) / Engine(s):**
<!-- e.g., Blender 5.2 LTS (EEVEE Next + Cycles CUDA), Blender 3.6 LTS -->
