import sys
from pathlib import Path

_CUR = Path(__file__).resolve().parent
_ROOT = _CUR.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_CUR) not in sys.path:
    sys.path.insert(0, str(_CUR))
# Agentic-only dependencies take precedence within this service process.
_packages = Path(__file__).resolve().parent / "runtime" / "packages"
if _packages.is_dir():
    sys.path.insert(0, str(_packages))
