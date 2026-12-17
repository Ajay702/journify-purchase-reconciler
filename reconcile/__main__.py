"""python3 -m reconcile <command>

  ingest    data/raw/online_retail.zip -> data/invoices.csv
  eval      full evaluation (writes results/eval.json and src/data/*.json)
  quick     one-seed evaluation that asserts the targets
  run       reconcile a JSONL stream: python3 -m reconcile run events.jsonl > decisions.jsonl
"""

import json
import sys

from . import engine, evaluate, ingest


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd == "ingest":
        return ingest.main(argv[1:])
    if cmd == "eval":
        return evaluate.main([])
    if cmd == "quick":
        return evaluate.main(["--quick"])
    if cmd == "run":
        src = open(argv[2]) if len(argv) > 2 else sys.stdin
        events = [json.loads(line) for line in src if line.strip()]
        res = engine.reconcile(events)
        for c in res["clusters"]:
            print(json.dumps({"members": c["members"], "canonical": c["canonical"],
                              "confidence": c["confidence"], "plan": c["plan"]}))
        print(json.dumps({"review_queue": len(res["review"]), "stats": res["stats"]}), file=sys.stderr)
        return 0
    print(__doc__)
    return 0


sys.exit(main(sys.argv))
