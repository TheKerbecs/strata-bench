"""Start and stop a private Strata server from an installed model's install JSON."""
import json, os, signal, subprocess, time, urllib.request

_C = os.path.expanduser("~/.local/share/strata/components/control/")
CTRL = os.environ.get("STRATA_CONTROL") or _C + json.load(open(_C + "active.json"))["folder"]   # the version Strata itself runs


def mem_avail_gib():
    for l in open("/proc/meminfo"):
        if l.startswith("MemAvailable:"): return int(l.split()[1]) / 2**20
    return 99.0


def write_config(install, path, log, port, ctx, parallel=None, ple=None):
    """Copy the install JSON with a fixed context, the given slots, no key, no lazy load."""
    c = json.load(open(install))
    for k in ("args", "args_written"):
        if k not in c: continue
        a = c[k]
        for flag, val in (("--max-context", str(ctx)), ("--kv-resident", "16384"), ("--vram-reserve-mib", "1228"), ("--prefill", "4096")):
            if flag in a: a[a.index(flag) + 1] = val
            else: a += [flag, val]
        if ple: a[a.index("--ple-gguf") + 1] = ple
    for k in ("api_key", "api_keys", "lazy_load", "parallel"): c.pop(k, None)
    if parallel: c["parallel"] = parallel
    c["port"], c["log"] = port, log
    json.dump(c, open(path, "w"), indent=1)


def start(cfg, port, server_log, timeout=900):
    """Start the server; returns (process, None) once /health answers, or (process, reason) on failure."""
    p = subprocess.Popen([CTRL + "/python/bin/python3.12", CTRL + "/serve/server.py", "--engine", "strata", "--config", cfg,
                          "--port", str(port)], cwd=CTRL, stdout=open(server_log, "w"), stderr=subprocess.STDOUT,
                         start_new_session=True)
    t, low = time.time(), 0
    while True:
        if p.poll() is not None: return p, f"server exited rc={p.returncode}"
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5); return p, None
        except Exception: time.sleep(3)
        low = low + 1 if mem_avail_gib() < 1.5 else 0      # 3 low reads in a row = the machine is swapping
        if low >= 3: return p, "RAM exhausted while starting"
        if time.time() - t > timeout: return p, f"not ready after {timeout // 60} min"


def stop(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        try: p.wait(90)
        except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError: pass                       # already gone
    time.sleep(8)
