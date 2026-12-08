import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# tools/ holds stand-alone scripts, not a package; make them importable for tests.
sys.path.insert(0, str(ROOT / "tools"))
