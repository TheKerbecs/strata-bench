"""Single-user bench of an installed Strata model on its own port (production server untouched).

usage: serve1.py NAME INSTALL_JSON OUT.jsonl [--ple PATH] [--port 8191]
Starts a 1M-context, 1-slot server from the install JSON, runs bench.py against it, stops it.
Logs go next to OUT.jsonl.
"""
import os, subprocess, sys
from strata_common import Server, write_config

name, install, out = sys.argv[1], sys.argv[2], sys.argv[3]
opt = dict(zip(sys.argv[4::2], sys.argv[5::2]))
port, d = int(opt.get("--port", 8191)), os.path.dirname(os.path.abspath(out))
cfg = os.path.join(d, f"{name}-single.cfg.json")
write_config(install, cfg, os.path.join(d, f"{name}-single.engine.log"), port, 1048576, ple=opt.get("--ple"))
srv = Server(cfg, port, os.path.join(d, f"{name}-single.server.log"), os.path.join(d, f"{name}-single.engine.log"))
try:
    if srv.why: sys.exit(srv.why)
    sys.exit(subprocess.call([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "bench.py"),
                              name, f"http://127.0.0.1:{port}", out]))
finally:
    srv.stop()
