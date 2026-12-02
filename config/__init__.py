"""Load local API settings, with credential-free defaults for fresh checkouts."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_config_dir = Path(__file__).parent
if not (_config_dir / "model_api.py").exists():
    _spec = spec_from_file_location(f"{__name__}.model_api", _config_dir / "model_api.example.py")
    model_api = module_from_spec(_spec)
    sys.modules[_spec.name] = model_api
    _spec.loader.exec_module(model_api)
