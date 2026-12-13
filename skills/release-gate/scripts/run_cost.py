#!/usr/bin/env python3
"""Token report for one release-gate run, read from the Claude Code session transcripts.

  run_cost.py [--session ID | --transcript PATH] [--since ISO] [--line 120000] [--json]
        full report, for the close-out
  run_cost.py --running [--session ID | --transcript PATH] [--line 120000]
        stage-boundary check: unfinished agents over the line; exit 1 if any

--session defaults to $CLAUDE_CODE_SESSION_ID (the coordinator's own session) and is looked up as
<CLAUDE_CONFIG_DIR or ~/.claude>/projects/*/<session>.jsonl. Its subagents are read from the
`subagents/` folder beside it. The report gives total tokens, tokens by role and by model, agents
over the context line, the number of review agents, and role/model mismatches. Roles come from
agent names of the form <piece>-<role>[N]-<model>, for example `auth-test2-sonnet`.

Tokens processed = input + output + cache read + cache write. It counts what each turn re-read, so
it tracks cost better than output alone; turning it into money needs your own price list.
"""
import argparse
import collections
import glob
import json
import os
import sys
from pathlib import Path

FAMILIES = ("opus", "sonnet", "haiku")
ROLE_WORDS = [  # first match wins
    ("ruling", ("ruling",)),
    ("review", ("review", "red-team", "redteam")),
    ("tester", ("test",)),
    ("scout", ("prior-art", "scout")),
    ("coordinator", ("coordinator",)),
    ("builder", ("fix", "build")),
]
# Roles whose model is fixed by the skill's model table. Reviews and rulings may use any model.
ALLOWED = {"tester": {"sonnet", "haiku"}, "scout": {"sonnet", "haiku"}, "builder": {"opus"},
           "coordinator": {"opus", "sonnet"}}
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def family(model):
    for name in FAMILIES:
        if name in (model or ""):
            return name
    return model or "unknown"


def role_of(text):
    t = (text or "").lower()
    for role, words in ROLE_WORDS:
        if any(w in t for w in words):
            return role
    return "other"


def find_main(session):
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    hits = glob.glob(str(root / "projects" / "*" / f"{session}.jsonl"))
    return Path(hits[0]) if hits else None


def scan(path, since):
    agg = collections.Counter()
    seen, msgs, maxctx, lastctx, model, first, last = set(), 0, 0, 0, None, None, None
    with open(path, errors="replace") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            ts = d.get("timestamp")
            if since and ts and ts < since:
                continue
            m = d.get("message") or {}
            u = m.get("usage") if isinstance(m, dict) else None
            if not u or m.get("model") == "<synthetic>" or m.get("id") in seen:
                continue
            seen.add(m.get("id"))
            msgs += 1
            model = m.get("model") or model
            first, last = first or ts, ts or last
            for k in USAGE_KEYS:
                agg[k] += u.get(k) or 0
            lastctx = sum(u.get(k) or 0 for k in USAGE_KEYS if k != "output_tokens")
            maxctx = max(maxctx, lastctx)
    if not msgs:
        return None
    return {"tokens": sum(agg.values()), "model": family(model), "msgs": msgs, "maxctx": maxctx,
            "lastctx": lastctx, "cache_read": agg["cache_read_input_tokens"], "out": agg["output_tokens"],
            "first": first, "last": last}


def collect(main, since):
    rows = []
    r = scan(main, since)
    if r:
        r.update(name="coordinator (main session)", role="coordinator", finished=False)
        rows.append(r)
    for f in sorted((main.parent / main.stem / "subagents").glob("*.jsonl")):
        r = scan(f, since)
        if not r:
            continue
        meta = {}
        mf = f.with_suffix(".meta.json")
        if mf.is_file():
            try:
                meta = json.loads(mf.read_text())
            except ValueError:
                pass
        role = role_of(meta.get("name"))
        r.update(name=meta.get("name") or meta.get("description") or f.stem,
                 role=role if role != "other" else role_of(meta.get("description")),
                 finished=bool(meta.get("finished")))
        rows.append(r)
    return rows


def mtok(n):
    return round(n / 1e6, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    p.add_argument("--transcript", help="main transcript path (overrides --session lookup)")
    p.add_argument("--since", help="ISO timestamp; ignore API calls before it")
    p.add_argument("--line", type=int, default=120_000)
    p.add_argument("--running", action="store_true")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    main_path = Path(a.transcript) if a.transcript else (find_main(a.session) if a.session else None)
    if not main_path or not main_path.is_file():
        print("no transcript: pass --session or --transcript", file=sys.stderr)
        return 2
    rows = collect(main_path, a.since)

    if a.running:
        over = [r for r in rows if r["role"] != "coordinator" and not r["finished"] and r["lastctx"] > a.line]
        for r in over:
            print(f"OVER-LINE {r['name']} ctx={r['lastctx'] // 1000}k model={r['model']}")
        print(f"RUNNING-OVER-LINE {len(over)} (line {a.line // 1000}k)")
        return 1 if over else 0

    rows.sort(key=lambda r: -r["tokens"])
    total = sum(r["tokens"] for r in rows)
    by_role, by_model, n_role = collections.Counter(), collections.Counter(), collections.Counter()
    for r in rows:
        by_role[r["role"]] += r["tokens"]
        n_role[r["role"]] += 1
        by_model[r["model"]] += r["tokens"]
    over = [r for r in rows if r["maxctx"] > a.line]
    mismatch = [r for r in rows if r["role"] in ALLOWED and r["model"] not in ALLOWED[r["role"]]]
    reviews = [r for r in rows if r["role"] == "review"]
    report = {
        "transcript": str(main_path), "agents": len(rows), "total_mtok": mtok(total),
        "msgs": sum(r["msgs"] for r in rows), "cache_read_mtok": mtok(sum(r["cache_read"] for r in rows)),
        "window": [min((r["first"] for r in rows if r["first"]), default=None),
                   max((r["last"] for r in rows if r["last"]), default=None)],
        "by_role": {k: {"mtok": mtok(v), "agents": n_role[k], "pct": round(100 * v / total) if total else 0}
                    for k, v in by_role.most_common()},
        "by_model": {k: mtok(v) for k, v in by_model.most_common()},
        "over_line": {"line": a.line, "agents": len(over), "mtok": mtok(sum(r["tokens"] for r in over))},
        "reviews": len(reviews),
        "mismatch": [{"name": r["name"], "role": r["role"], "model": r["model"]} for r in mismatch],
    }
    if a.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"RUN {main_path.stem}  agents {report['agents']}  window {report['window'][0]} .. {report['window'][1]}")
    print(f"TOTAL {report['total_mtok']} Mtok processed  msgs {report['msgs']}  "
          f"cache-read {report['cache_read_mtok']} Mtok")
    print("BY ROLE  " + "  ".join(f"{k} {v['mtok']} Mtok ({v['pct']}%, {v['agents']})"
                                  for k, v in report["by_role"].items()))
    print("BY MODEL " + "  ".join(f"{k} {v} Mtok" for k, v in report["by_model"].items()))
    print(f"OVER LINE ({a.line // 1000}k): {len(over)} agents, {report['over_line']['mtok']} Mtok")
    for r in over:
        print(f"  {r['maxctx'] // 1000:4d}k {mtok(r['tokens']):7.1f} Mtok {r['model']:6s} {r['name'][:70]}")
    print(f"REVIEWS {len(reviews)}")
    print(f"ROLE/MODEL MISMATCH {len(mismatch)}")
    for r in mismatch:
        print(f"  {r['role']:8s} on {r['model']:6s} {r['name'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
