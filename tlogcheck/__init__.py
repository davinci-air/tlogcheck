"""tlogcheck: turn MAVLink telemetry logs (.tlog) into a field-ready preflight and flight report."""

__version__ = "0.1.0"

from .parser import load_session
from .analyze import analyze

__all__ = ["load_session", "analyze", "__version__"]
