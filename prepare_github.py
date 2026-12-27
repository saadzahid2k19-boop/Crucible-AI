"""Makes ../Crucible-AI-github, a clean copy of the project to upload.

Stays out: config.json (the place for a Gemini key), .venv, caches, logs and the first, unfinished round of marks.
Run:  "Prepare for GitHub.bat"   (or python prepare_github.py)
"""
import re
import shutil
import subprocess
import sys

from crucible.config import ROOT

CLEAN = ROOT.parent / "Crucible-AI-github"
FOLDERS = ["crucible", "data", "docs", "k8s", "results", "scripts", "tests"]
FILES = [".dockerignore", ".gitattributes", ".gitignore", "Dockerfile", "LICENSE", "README.md", "pytest.ini", "requirements.txt"]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmp", "*.log", "desktop.ini", "labels.json", "config.json", ".env",
                              "vendor", "crucible.js", "archivo*", "source-sans*", "OFL-archivo*", "OFL-source*")  # the old look
KEY = re.compile("AI" + r"za[0-9A-Za-z_\-]{20,}|hf" + r"_[A-Za-z0-9]{30,}|C:\\+Users\\+", re.I)
TEXT = {".py", ".json", ".jsonl", ".md", ".txt", ".bat", ".yml", ".yaml", ".html", ".css", ".js", ".sh"}


def main():
    workflow = ROOT / ".github" / "workflows" / "ci.yml"
    if not workflow.exists():
        raise SystemExit("ci.yml isn't in place yet. In the Crucible-AI folder, make a folder called .github, inside it one\n"
                         "called workflows, and put the ci.yml that Claude sent you in there. Then run this again.")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_site_data.py")], check=True)
    if subprocess.run([sys.executable, str(ROOT / "gate.py")]).returncode:
        raise SystemExit("\nStopped: the gate says a score dropped.")
    CLEAN.mkdir(exist_ok=True)
    for path in CLEAN.iterdir():  # empties the copy but keeps .git, so GitHub Desktop still knows it
        if path.name != ".git":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    for name in FILES + [p.name for pattern in ("*.py", "*.bat") for p in ROOT.glob(pattern)]:
        shutil.copy2(ROOT / name, CLEAN / name)
    for name in FOLDERS + [".github"]:
        shutil.copytree(ROOT / name, CLEAN / name, ignore=SKIP)
    files = [p for p in CLEAN.rglob("*") if p.is_file() and ".git" not in p.relative_to(CLEAN).parts[:1]]
    for path in files:
        if path.suffix in TEXT and path.name != "prepare_github.py":
            if KEY.search(path.read_text(encoding="utf-8", errors="ignore")):
                raise SystemExit(f"Stopped: {path.relative_to(CLEAN)} seems to hold a key or a folder on this laptop.")
    print(f"\nDone: {len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.1f} MB, no keys.\nThe folder to upload: {CLEAN}")


if __name__ == "__main__":
    main()
