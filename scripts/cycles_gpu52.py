"""Use the same GPU probe as the ZIP add-on without importing its Blender UI."""
from pathlib import Path
from runpy import run_path

_source = Path(__file__).resolve().parents[1] / "src" / "cyrene_silk_oneclick" / "cycles_gpu52.py"
configure = run_path(str(_source))["configure"]
