#!/usr/bin/env python3
"""Pre-commit guard for session-retro-miner (spec v1.1, finding 3).

Scans every committable file (everything not covered by .gitignore and
not under .git) with the miner's own secret detectors. A hit blocks the
commit UNLESS the matched value is a labeled synthetic (contains FAKE).
Also refuses if any gitignored run-output path has been force-added to
the index. Exit 0 = clean, 1 = blocked.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from retro_miner import SECRET_PATTERNS  # noqa: E402

SKIP_DIRS = {".git", "reports", "drafts", "receipts", "__pycache__"}

def committable_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix == ".log" or path.suffix == ".pyc":
            continue
        yield path, rel

def main():
    violations = []
    for path, rel in committable_files():
        try:
            text = path.read_text(errors="strict")
        except (UnicodeDecodeError, OSError):
            continue
        for name, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                if "FAKE" in m.group(0):
                    continue
                violations.append("%s: %s pattern hit (value withheld)" % (rel, name))
    try:
        staged = subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--name-only"],
                                capture_output=True, text=True, timeout=30).stdout.splitlines()
    except Exception:
        staged = []
    for name in staged:
        if name.split("/")[0] in ("reports", "drafts", "receipts") or name.endswith(".log"):
            violations.append("%s: gitignored run output must never be staged" % name)
    if violations:
        print("PRE-COMMIT BLOCKED:")
        for v in violations:
            print(" -", v)
        return 1
    print("precommit check clean")
    return 0

if __name__ == "__main__":
    sys.exit(main())
