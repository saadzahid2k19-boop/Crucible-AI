"""Where things live, and the settings in config.json (created the first time, never uploaded)."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
LABELS = DATA / "labels_quick.json"                                 # your marks
CONFIG_FILE = ROOT / "config.json"
DEFAULTS = {"gemini_api_key": ""}
# Gemini only ever runs on this laptop, so Lumen's laptop key is reused if Crucible has none of its own
LUMEN_CONFIG = ROOT.parent / "Lumen-AI" / "config.json"


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def gemini_key():
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    return (_read(CONFIG_FILE).get("gemini_api_key", "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()
            or _read(LUMEN_CONFIG).get("gemini_api_key", "").strip())


def load(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    """Writes to a temporary file first, so a crash halfway never leaves a broken file behind."""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
