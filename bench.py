"""Speed, accuracy (GSM8K-200, needles) and an image check against one OpenAI-compatible server.

usage: bench.py NAME BASE_URL OUT.jsonl        e.g. bench.py q4 http://127.0.0.1:8080 q4.jsonl
env:   BENCH_KEY    API key, if the server needs one
       BENCH_CORPUS long plain-text file (default corpus.txt next to this script), >= 800 KB
Appends one JSON line per measurement to OUT.jsonl. Timings come from llama.cpp-style "timings" in the reply.
"""
import base64, json, os, random, re, sys, time, urllib.request

name, url, out = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("BENCH_KEY", "")
CORPUS = open(os.environ.get("BENCH_CORPUS", os.path.join(HERE, "corpus.txt")), encoding="utf-8").read()
CPT = 2.8                     # chars per token, the low end for English text: prompts come out at or under the target
OUT = open(out, "a")


def chat(content, n, think=False):
    body = {"model": "x", "max_tokens": n, "temperature": 0, "seed": 1, "stream": False, "cache_prompt": False,
            "chat_template_kwargs": {"enable_thinking": think}, "messages": [{"role": "user", "content": content}]}
    head = {"Content-Type": "application/json"} | ({"Authorization": "Bearer " + KEY} if KEY else {})
    t = time.time()
    with urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(), head),
                                timeout=7200) as r:
        j = json.loads(r.read())
    return (j["choices"][0]["message"].get("content") or ""), j.get("timings") or {}, time.time() - t


def rec(**k):
    k["engine"] = name; OUT.write(json.dumps(k) + "\n"); OUT.flush()
    print(json.dumps({x: v for x, v in k.items() if x != "text"}), flush=True)


def text(tokens):
    return CORPUS[:int(tokens * CPT)]


# image: red square with "73", blue circle
img = base64.b64encode(open(os.path.join(HERE, "data/test-image.png"), "rb").read()).decode()
txt, tm, w = chat([{"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
                   {"type": "text", "text": "Describe the shapes, their colors, and the number written in the picture. One sentence."}], 120)
rec(part="image", ok=all(s in txt.lower() for s in ("red", "blue", "73")), wall=round(w, 1), text=txt)

# speed: 4K twice (the first one is warm-up), 32K, 128K; a unique first line defeats prompt caching
for cell, n in (("4k", 4000), ("4k", 4000), ("32k", 32000), ("128k", 128000)):
    txt, tm, w = chat(f"[{time.time()}]\n" + text(n) + "\n\nSummarise the text above.", 256)
    rec(part="speed", cell=cell, pn=tm.get("prompt_n"), pp=round(tm.get("prompt_per_second") or 0, 1),
        tg=round(tm.get("predicted_per_second") or 0, 1), draft=f'{tm.get("draft_n_accepted")}/{tm.get("draft_n")}', wall=round(w, 1))

# needles: 8K / 64K / 200K tokens x depth 10 / 50 / 90 %
rnd = random.Random(7)
for L in (8000, 64000, 200000):
    hay = text(L)
    for d in (0.1, 0.5, 0.9):
        code = f"{rnd.choice(['PURPLE','AMBER','COBALT','OLIVE'])}-{rnd.choice(['HARMONICA','LANTERN','GLACIER','FALCON'])}-{rnd.randint(1000, 9999)}"
        cut = int(len(hay) * d)
        p = (hay[:cut] + f"\n\nIMPORTANT NOTE: the secret code word for the archive vault is {code}.\n\n" + hay[cut:]
             + "\n\nQuestion: what is the secret code word for the archive vault? Answer with the code word only.")
        txt, tm, w = chat(p, 48)
        rec(part="needle", L=L, depth=d, found=code in txt, pn=tm.get("prompt_n"), pp=round(tm.get("prompt_per_second") or 0, 1),
            wall=round(w, 1), text=txt.strip()[:80])

# GSM8K-200, thinking off, greedy
G = json.load(open(os.path.join(HERE, "data/gsm8k-200.json")))
right = 0
for i, g in enumerate(G):
    txt, tm, w = chat(g["q"] + "\n\nSolve it step by step, then end with a final line of the form 'Answer: <number>'.", 768)
    m = re.findall(r"Answer:\s*\$?\s*(-?[\d,]*\.?\d+)", txt) or re.findall(r"-?\d[\d,]*\.?\d*", txt)
    got = m[-1].replace(",", "").rstrip(".") if m else None
    ok = got is not None and abs(float(got) - float(g["a"])) < 1e-6
    right += ok
    rec(part="gsm8k", i=i, ok=ok, got=got, want=g["a"], tg=round(tm.get("predicted_per_second") or 0, 1), n=tm.get("predicted_n"))
rec(part="gsm8k_total", right=right, of=len(G))
