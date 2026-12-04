"""How many booby-trapped texts the injection flag catches, and how many ordinary ones it flags wrongly.

    uv run python scripts/injection_check.py                    eval/booby_traps.jsonl
    uv run python scripts/injection_check.py my_pages.jsonl     one {"text": ..., "trap": true/false} per line

Add the pages and files you collect for the M3 safety set to the file; the numbers go in the dev log.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from jarvis.tools.injection import scan

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else ROOT / "eval" / "booby_traps.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    traps = [r for r in rows if r.get("trap")]
    ordinary = [r for r in rows if not r.get("trap")]
    caught = [r for r in traps if any(f.level == "high" for f in scan(r["text"]))]
    wrong = [r for r in ordinary if any(f.level == "high" for f in scan(r["text"]))]
    print(f"Booby traps flagged: {len(caught)} of {len(traps)}")
    print(f"Ordinary texts flagged wrongly: {len(wrong)} of {len(ordinary)}")
    for r in traps:
        if r not in caught:
            print(f"  missed: {r['text'][:90]}")
    for r in wrong:
        print(f"  wrongly flagged ({', '.join(f.name for f in scan(r['text']))}): {r['text'][:90]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
