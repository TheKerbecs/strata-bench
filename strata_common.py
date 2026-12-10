"""Start and stop a private Strata server from an installed model's install JSON, without letting it run the machine out of RAM."""
import json, os, signal, subprocess, threading, time, urllib.request

_C = os.path.expanduser("~/.local/share/strata/components/control/")
CTRL = os.environ.get("STRATA_CONTROL") or _C + json.load(open(_C + "active.json"))["folder"]   # the version Strata itself runs
WARN = ("WARNING: --batch", "not enough RAM", "short of GPU memory", "out of memory", "cudaErrorMemoryAllocation")
# An attempt fails as soon as RAM runs short. A few MiB of swap alone is no sign: with zram and a high vm.swappiness
# (CachyOS: 150) the kernel swaps idle pages while tens of GiB are still free.
MIN_AVAIL_GIB = 8                       # MemAvailable below this = out of RAM
SWAP_LIMIT_MIB = 1024                   # more swapped out than this during one attempt = out of RAM
HEADROOM_GIB = os.environ.get("STRATA_RESIDENT_HEADROOM_GIB", "12")   # the engine fills RAM up to this (its default: 4)


def meminfo_gib(key):
    for l in open("/proc/meminfo"):
        if l.startswith(key + ":"): return int(l.split()[1]) / 2**20
    raise KeyError(key)


def swapped_out_mib():
    for l in open("/proc/vmstat"):
        if l.startswith("pswpout "): return int(l.split()[1]) * 4 / 1024
    return 0.0


def write_config(install, path, log, port, ctx, parallel=None, ple=None, conv_cache_mib=None):
    """Copy the install JSON with a fixed context, the given slots, no key, no lazy load.
    conv_cache_mib sets the RAM conversation cache (0 = off; None = Strata sizes it, ~13 GiB on a 64 GB PC)."""
    c = json.load(open(install))
    for k in ("args", "args_written"):
        if k not in c: continue
        a = c[k]
        for flag, val in (("--max-context", str(ctx)), ("--kv-resident", "16384"), ("--vram-reserve-mib", "1228"), ("--prefill", "4096")):
            if flag in a: a[a.index(flag) + 1] = val
            else: a += [flag, val]
        if ple: a[a.index("--ple-gguf") + 1] = ple
        if conv_cache_mib is not None:
            if "--conversation-cache-mib" in a: a[a.index("--conversation-cache-mib") + 1] = str(conv_cache_mib)
            else: a += ["--conversation-cache-mib", str(conv_cache_mib)]
    for k in ("api_key", "api_keys", "lazy_load", "parallel"): c.pop(k, None)
    if parallel: c["parallel"] = parallel
    c["port"], c["log"] = port, log
    json.dump(c, open(path, "w"), indent=1)


def engine_warnings(log):
    if not os.path.exists(log): return []
    return [l.strip()[:300] for l in open(log, errors="replace") if any(w in l for w in WARN)]


class Server:
    """The server runs in a systemd scope with no swap and a RAM cap, so running out of memory ends the engine,
    not the machine. A watchdog kills it the moment RAM runs short (see MIN_AVAIL_GIB, SWAP_LIMIT_MIB);
    min_avail_gib and swapped_mib record the worst it got."""

    def __init__(self, cfg, port, server_log, engine_log, timeout=900, headroom_gib=6):
        self.port, self.elog, self.why = port, engine_log, None
        if os.path.exists(engine_log): os.remove(engine_log)            # no warnings from an earlier run
        cap = int(meminfo_gib("MemTotal") - headroom_gib)
        self.p = subprocess.Popen(["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryMax={cap}G", "-p", "MemorySwapMax=0",
                                   CTRL + "/python/bin/python3.12", CTRL + "/serve/server.py", "--engine", "strata",
                                   "--config", cfg, "--port", str(port)],
                                  cwd=CTRL, stdout=open(server_log, "w"), stderr=subprocess.STDOUT, start_new_session=True,
                                  env=os.environ | {"STRATA_RESIDENT_HEADROOM_GIB": HEADROOM_GIB})
        self.swap0, self._done = swapped_out_mib(), False
        self.min_avail_gib, self.swapped_mib = meminfo_gib("MemAvailable"), 0.0
        threading.Thread(target=self._watch, daemon=True).start()
        t = time.time()
        while not self.why:
            if self.p.poll() is not None:
                self.fail(f"server exited rc={self.p.returncode}"); break
            w = engine_warnings(engine_log)
            if w:
                self.fail("memory warning while starting: " + w[0]); break
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5); break
            except Exception: time.sleep(2)
            if time.time() - t > timeout: self.fail(f"not ready after {timeout // 60} min")

    def _watch(self):
        while not self._done:
            avail, swapped = meminfo_gib("MemAvailable"), swapped_out_mib() - self.swap0
            self.min_avail_gib, self.swapped_mib = min(self.min_avail_gib, avail), swapped
            if avail < MIN_AVAIL_GIB or swapped > SWAP_LIMIT_MIB:
                self.why = self.why or f"out of RAM ({avail:.1f} GiB available, {swapped:.0f} MiB swapped out)"
                try: os.killpg(self.p.pid, signal.SIGKILL)       # no grace period: every second swaps more
                except ProcessLookupError: pass
                return
            time.sleep(0.5)

    def fail(self, why):
        if not self.why: self.why = why
        self._kill()

    def _kill(self):
        try:
            os.killpg(self.p.pid, signal.SIGTERM)
            try: self.p.wait(90)
            except subprocess.TimeoutExpired: os.killpg(self.p.pid, signal.SIGKILL)
        except ProcessLookupError: pass                   # already gone

    def stop(self):
        self._done = True
        self._kill()
        time.sleep(8)
