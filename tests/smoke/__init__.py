"""Explicit integration checks. Some require live client accounts."""
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
for _sub in ("app", "legacy"):
    _path = str(_ROOT / _sub)
    if _path not in sys.path:
        sys.path.insert(0, _path)
