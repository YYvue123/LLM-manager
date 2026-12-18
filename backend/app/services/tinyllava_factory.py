"""Load the training-launch helpers without importing them into the training environment."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from app.config import settings

_MODULE = None


def launch():
    global _MODULE
    if _MODULE is None:
        path = Path(__file__).resolve().parents[3] / "training" / "tinyllava" / "factory_launch.py"
        spec = spec_from_file_location("tinyllava_factory_launch", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


def factory_root():
    return launch().resolve_factory_root(settings.HXPROJECT_ROOT, settings.TINYLLAVA_FACTORY_ROOT)


def ascend_interpreter():
    """Configured Ascend interpreter, or the Factory checkout's prepared venv."""
    configured = (settings.ASCEND_TRAIN_PYTHON or "").strip()
    if configured:
        return configured
    return launch().discover_ascend_python(factory_root()) or ""
