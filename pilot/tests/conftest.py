"""pytest loads this first: put the folder containing pleasure_experiments/
on the import path, so `python -m pytest tests` works from pilot/ (or from
any other folder)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
