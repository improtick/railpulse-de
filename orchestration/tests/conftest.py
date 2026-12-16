"""Make ``include`` importable however pytest is started (astro dev pytest or locally)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
