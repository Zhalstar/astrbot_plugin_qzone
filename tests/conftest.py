"""Shared fixtures for QQ Space plugin tests."""

import os
import sys
import tempfile
from pathlib import Path

# Keep AstrBot from creating its runtime data directory inside the repo.
os.environ.setdefault("ASTRBOT_ROOT", tempfile.mkdtemp(prefix="astrbot-qzone-test-"))

# Import the plugin as a package, regardless of the AstrBot data directory layout.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
