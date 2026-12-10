"""Compare two bench.py result files.  usage: compare.py BASE.jsonl NEW.jsonl"""
import json, statistics as st, sys

A, B = ([json.loads(l) for l in open(f) if l.strip()] for f in sys.argv[1:3])


def speed(rs):                                            # the first 4K run is warm-up
    s = [r for r in rs if r["part"] == "speed"]
    return {r["cell"] + ("" if i else " (cold)"): r for i, r in enumerate(s)}


def pct(a, b): return f"{(b / a - 1) * 100:+.1f}%" if a else "n/a"


sa, sb = speed(A), speed(B)
for k in sa:
    a, b = sa[k], sb[k]
    print(f"{k:12} prompt {a['pp']:7.1f} -> {b['pp']:7.1f} ({pct(a['pp'], b['pp'])})   gen {a['tg']:6.1f} -> {b['tg']:6.1f} ({pct(a['tg'], b['tg'])})")
warm = [k for k in sa if "cold" not in k]
for f in ("pp", "tg"):
    a, b = st.mean(sa[k][f] for k in warm), st.mean(sb[k][f] for k in warm)
    print(f"mean {f} (warm): {a:.1f} -> {b:.1f} ({pct(a, b)})")

na, nb = [r for r in A if r["part"] == "needle"], [r for r in B if r["part"] == "needle"]
print(f"needles: {sum(r['found'] for r in na)}/{len(na)} -> {sum(r['found'] for r in nb)}/{len(nb)}",
      [f"L={x['L']} d={x['depth']}" for x, y in zip(na, nb) if x["found"] and not y["found"]] or "")
print("image:", [r["ok"] for r in A if r["part"] == "image"], "->", [r["ok"] for r in B if r["part"] == "image"])
ga, gb = [r for r in A if r["part"] == "gsm8k"], [r for r in B if r["part"] == "gsm8k"]
print(f"gsm8k: {sum(r['ok'] for r in ga)}/{len(ga)} -> {sum(r['ok'] for r in gb)}/{len(gb)}, "
      f"mean answer tokens {st.mean(r['n'] or 0 for r in ga):.0f} -> {st.mean(r['n'] or 0 for r in gb):.0f}")
