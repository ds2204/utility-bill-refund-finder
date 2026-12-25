"""Rebuild everything that does not need an API key, then re-check the saved letters."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from refund_finder import audit, letters, report, score, simulate, verify  # noqa: E402

for step in (simulate.run, audit.run, score.run, letters.write_packets, verify.run, report.run):
    print(f"\n=== {step.__module__}")
    step()
