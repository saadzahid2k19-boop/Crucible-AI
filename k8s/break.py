"""Switches off the "real number, wrong meaning" detector. Only used to build the broken image."""
from pathlib import Path

path = Path("crucible/detectors.py")
before = path.read_text(encoding="utf-8")
after = before.replace("for detail in wrong_meanings(case):", "for detail in []:")
assert before != after, "nothing was broken: the detector's code has changed"
path.write_text(after, encoding="utf-8")
