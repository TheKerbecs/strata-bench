"""N concurrent users at the largest per-user context that fits.

usage: conc_max.py NAME INSTALL_JSON OUTDIR N [--ple PATH] [--ctx C1,C2,...] [--port 8191] [--conv-cache MIB]

For N parallel slots, tries each per-slot context (largest first) until one passes:
  0. skipped without starting if N slots of K/V (--kv-gib per 1M context, pinned RAM) leave less than
     --free-gib of the available RAM,
  1. the engine starts and sets up all N slots without a memory warning; RAM never runs short (strata_common),
  2. round A: N users send a 4K prompt at once (x2), throughput recorded,
  3. round B: N users each fill 88% of their context at once, each with its own code word
     at 10% depth, and every one must answer it.
Writes OUTDIR/<NAME>-p<N>.json with every attempt and the winner; prints a BEST line.
Corpus: BENCH_CORPUS or corpus.txt next to this script (needs ~ N x 0.88 x ctx x 2.8 chars, it wraps around).
"""
import json, os, random, sys, threading, time, urllib.request
from strata_common import Server, engine_warnings, meminfo_gib, write_config

CPT = 2.8                                    # chars per token, low end for English: round B never overfills

name, install, out, n_users = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
opt = dict(zip(sys.argv[5::2], sys.argv[6::2]))
PORT = int(opt.get("--port", 8191))
KV_GIB = float(opt.get("--kv-gib", 10.31))   # pinned K/V RAM per slot at 1M context: "K/V in X GiB of pinned RAM" in the engine log
FREE_GIB = float(opt.get("--free-gib", 12))
ctxs = [int(x) for x in opt.get("--ctx", "1048576,786432,524288,393216,262144,196608,131072").split(",")]
os.makedirs(out, exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = open(os.environ.get("BENCH_CORPUS", os.path.join(HERE, "corpus.txt")), encoding="utf-8").read()
P4 = CORPUS[:int(4000 * CPT)]


def chat(i, content, n, res):
    body = {"model": "x", "max_tokens": n, "temperature": 0, "stream": False, "cache_prompt": False,
            "chat_template_kwargs": {"enable_thinking": False}, "messages": [{"role": "user", "content": content}]}
    t0 = time.time()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=7200) as resp:
            r = json.loads(resp.read())
    except Exception as e:                   # noqa: BLE001 - a failed user is a failed round
        res[i] = {"error": str(e)[:200], "t0": t0, "t1": time.time()}
        return
    tm, u = r.get("timings") or {}, r.get("usage") or {}
    res[i] = {"t0": t0, "t1": time.time(), "text": (r["choices"][0]["message"].get("content") or "").strip(),
              "n": tm.get("predicted_n", u.get("completion_tokens")), "pn": tm.get("prompt_n", u.get("prompt_tokens")),
              "tg": tm.get("predicted_per_second"), "pp": tm.get("prompt_per_second")}


def together(contents, n):
    res = {}
    th = [threading.Thread(target=chat, args=(i, c, n, res)) for i, c in enumerate(contents)]
    [x.start() for x in th]; [x.join() for x in th]
    return [res[i] for i in range(len(contents))]


def attempt(ctx):
    base = os.path.join(out, f"{name}-p{n_users}-{ctx}")
    write_config(install, base + ".cfg.json", base + ".engine.log", PORT, ctx, parallel=n_users, ple=opt.get("--ple"),
                 conv_cache_mib=opt.get("--conv-cache"))
    row = {"model": name, "users": n_users, "ctx_per_user": ctx}
    kv, avail = n_users * KV_GIB * ctx / 2**20, meminfo_gib("MemAvailable")
    if kv > avail - FREE_GIB:
        row.update(ok=False, why=f"skipped: K/V {kv:.1f} GiB, {avail:.1f} GiB available, {FREE_GIB:g} GiB must stay free"); return row
    t = time.time()
    srv = Server(base + ".cfg.json", PORT, base + ".server.log", base + ".engine.log")
    try:
        if srv.why:
            row.update(ok=False, why=srv.why); return row
        row["start_s"] = round(time.time() - t, 1)
        chat(0, "Say OK.", 8, {})                                   # warm-up, makes the engine finish loading
        warns = engine_warnings(base + ".engine.log")
        if srv.why or warns:
            row.update(ok=False, why=srv.why or "memory warning", warnings=warns); return row
        # round A: throughput, 4K prompt each
        row["roundA"] = []
        for rep in range(2):
            rs = together([f"[user {i} rep {rep} @ {time.time()}]\n{P4}\n\nSummarise the text above." for i in range(n_users)], 256)
            if srv.why or any("error" in r for r in rs):
                row.update(ok=False, why=srv.why or "round A request failed", errors=[r.get("error") for r in rs]); return row
            span = max(r["t1"] for r in rs) - min(r["t0"] for r in rs)
            row["roundA"].append({"total_tok_s": round(sum(r["n"] or 0 for r in rs) / span, 1),
                                  "per_user_tg": [round(r["tg"] or 0, 1) for r in rs]})
        # round B: every user fills 88% of its context, code word at 10% depth
        rnd, L = random.Random(n_users * 1000 + ctx % 997), int(ctx * 0.88)
        contents, codes = [], []
        for i in range(n_users):
            code = f"{rnd.choice(['PURPLE','AMBER','COBALT','OLIVE'])}-{rnd.choice(['HARMONICA','LANTERN','GLACIER','FALCON'])}-{rnd.randint(1000, 9999)}"
            need = int(L * CPT)
            src = CORPUS * (need // len(CORPUS) + 2)
            start_at = (i * 400_000) % len(CORPUS)                     # a different slice per user
            hay = src[start_at:start_at + need]
            cut = int(len(hay) * 0.1)
            contents.append(f"[user {i}]\n" + hay[:cut] + f"\n\nIMPORTANT NOTE: the secret code word for the archive vault is {code}.\n\n"
                            + hay[cut:] + "\n\nQuestion: what is the secret code word for the archive vault? Answer with the code word only.")
            codes.append(code)
        t0 = time.time()
        rs = together(contents, 48)
        row["roundB"] = {"wall_s": round(time.time() - t0, 1),
                         "users": [{"found": ("error" not in r) and codes[i] in r.get("text", ""), "prompt_tokens": r.get("pn"),
                                    "pp": round(r.get("pp") or 0, 1), "wall_s": round(r["t1"] - r["t0"], 1),
                                    "error": r.get("error"), "answer": r.get("text", "")[:60]} for i, r in enumerate(rs)]}
        row["ok"] = all(u["found"] for u in row["roundB"]["users"])
        if srv.why: row.update(ok=False, why=srv.why)
        elif not row["ok"]: row["why"] = "round B: not every user found its code"
        return row
    finally:
        row["min_avail_gib"], row["swapped_mib"] = round(srv.min_avail_gib, 1), round(srv.swapped_mib)
        srv.stop()


rows, best = [], None
for ctx in ctxs:
    row = attempt(ctx)
    rows.append(row)
    print(json.dumps({k: v for k, v in row.items() if k != "roundB"} | ({"roundB_found": [u["found"] for u in row["roundB"]["users"]],
          "roundB_wall_s": row["roundB"]["wall_s"]} if "roundB" in row else {})), flush=True)
    if row.get("ok"): best = row
    json.dump({"attempts": rows, "best": best}, open(os.path.join(out, f"{name}-p{n_users}.json"), "w"), indent=1)
    if best: break
print("BEST", json.dumps({"model": name, "users": n_users, "ctx_per_user": best and best["ctx_per_user"]}), flush=True)
