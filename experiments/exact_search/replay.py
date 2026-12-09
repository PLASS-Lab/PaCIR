"""Execute standalone non-risk queries against public PaCIR code and inputs."""

import argparse
import ctypes
from ctypes import wintypes
import gzip
import json
import os
from pathlib import Path
import subprocess
import sysconfig
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WALL_SECONDS = 120
MEMORY_BYTES = 768 * 1024 ** 2


def load_json(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return json.load(file)


def build_input(entry, panel, public_inputs):
    wid, n = entry["window"], entry["prefix"]
    different = ()
    if wid.startswith("s-"):
        size, supports = panel["synthetic"][wid]
    elif wid.startswith("control-"):
        _, length, family, width = wid.split("-")
        if n != int(length) or n not in (48, 64):
            raise ValueError(wid)
        supports = [[0, 1], [1, 2], [0, 2]] if family == "sat" else [[0, 1], [0, 1], [0, 1, 2]]
        if width == "loose":
            for i, domain in enumerate(supports):
                domain.append(i + 3)
        for i in range(4, n + 1):
            supports.append([0, 1] + [2+j for j in range(6) if (i-4) & (1 << j)])
        size, different = 8, ((1, 2), (1, 3), (2, 3))
    else:
        window = public_inputs[wid]
        size, supports = window["candidate_count"], window["supports"]
    if n > len(supports):
        raise ValueError(f"Invalid cutoff {wid}/{n}")
    return {"asset_count": size, "supports": supports[:n], "different": different}


def solve(payload, method):
    from engine_witness import evaluate
    from monitor import Fragment, Problem
    names = [f"a{i:06d}" for i in range(payload["asset_count"])]
    assets = frozenset(names)
    n = len(payload["supports"])
    slots = tuple(f"e{i}" for i in range(min(n, len(names))))
    active = frozenset(slots)
    fragments = tuple(Fragment(frozenset(names[a] for a in s), active) for s in payload["supports"])
    problem = Problem(assets, slots, {s: assets for s in slots}, fragments, 1,
                      (), tuple(map(tuple, payload["different"])))
    result = evaluate(problem, n, method, standalone=True, external_only=True)
    return result["verdict"]


def peak_rss_reader(pid, handle=None):
    if os.name == "nt":
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("Other", ctypes.c_size_t * 6)]

        get_memory = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get_memory.restype = wintypes.BOOL

        def read():
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            if not get_memory(handle, ctypes.byref(counters), counters.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            return counters.PeakWorkingSetSize
        return read
    if sys.platform.startswith("linux"):
        source = Path(f"/proc/{pid}/status")

        def read():
            for line in source.read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
            return 0
        return read
    raise RuntimeError("Fresh bounded replay supports Windows and Linux; recorded verification is portable.")


def worker_environment():
    env = dict(os.environ, PYTHONHASHSEED="0")
    executable = sys.executable
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        # The Windows venv executable is a launcher. Monitor the interpreter that
        # actually executes SAT and make the active venv's packages importable.
        executable = sys._base_executable
        packages = [sysconfig.get_path("purelib"), sysconfig.get_path("platlib")]
        extra = env.get("PYTHONPATH", "")
        if extra:
            packages.extend(extra.split(os.pathsep))
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(packages))
        env.pop("__PYVENV_LAUNCHER__", None)
    return executable, env


def bounded_solve(payload, arm):
    executable, env = worker_environment()
    start = monotonic()
    proc = subprocess.Popen([executable, "-B", __file__, "--worker", arm],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True)
    try:
        resident = peak_rss_reader(proc.pid, int(proc._handle) if os.name == "nt" else None)
        proc.stdin.write(json.dumps({"pid": proc.pid, "input": payload}))
        proc.stdin.close()
        peak = 0
        while proc.poll() is None:
            try:
                peak = max(peak, resident())
            except OSError:
                if proc.poll() is None:
                    raise
            if peak > MEMORY_BYTES:
                raise RuntimeError(f"{arm} exceeded the RSS limit ({MEMORY_BYTES} bytes)")
            if monotonic() - start > WALL_SECONDS:
                raise RuntimeError(f"{arm} exceeded the wall limit ({WALL_SECONDS} s)")
            try:
                proc.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass
        if proc.returncode:
            raise RuntimeError(f"{arm} worker exited with code {proc.returncode}")
        if monotonic() - start > WALL_SECONDS:
            raise RuntimeError(f"{arm} exceeded the wall limit ({WALL_SECONDS} s)")
        record = json.load(proc.stdout)
        if record["pid"] != proc.pid or record["peak_rss_bytes"] <= 0:
            raise RuntimeError("Could not verify PID and RSS of the solver process")
        peak = max(peak, record["peak_rss_bytes"])
        if peak > MEMORY_BYTES:
            raise RuntimeError(f"{arm} exceeded the RSS limit ({MEMORY_BYTES} bytes)")
        return record["verdict"]
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        if not proc.stdin.closed:
            proc.stdin.close()
        proc.stdout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", default="smoke",
                        choices=("smoke", "controls", "synthetic", "prior", "diagnostic", "corpus", "all"))
    parser.add_argument("--worker", choices=("iterative", "witness"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        request = json.load(sys.stdin)
        pid = os.getpid()
        if pid != request["pid"]:
            raise RuntimeError("The monitored process is not the SAT worker")
        answer = solve(request["input"], args.worker)
        # -1 is the Windows pseudo-handle for the current process.
        peak = peak_rss_reader(pid, -1 if os.name == "nt" else None)()
        print(json.dumps({"pid": pid, "verdict": answer, "peak_rss_bytes": peak}))
        return
    panel = load_json(HERE / "standalone_panel.json.gz")
    if args.group == "smoke":
        keys = {"control-48-sat-tight", "control-48-unsat-tight"}
        rows = [r for r in panel["queries"] if r["window"] in keys]
    else:
        rows = [r for r in panel["queries"] if args.group in ("all", r["group"])]
    counts = {"smoke": 2, "controls": 8, "prior": 5, "diagnostic": 1,
              "corpus": 197, "synthetic": 60, "all": 271}
    if len(rows) != counts[args.group]:
        raise ValueError("Incomplete selection")
    public = load_json(ROOT / "data" / "inputs.json.gz") if any(r["window"].startswith("w") for r in rows) else {}
    from collections import Counter
    answers = Counter()
    for i, entry in enumerate(rows):
        payload = build_input(entry, panel, public)
        methods = ("iterative", "witness") if i % 2 == 0 else ("witness", "iterative")
        for method in methods:
            answer = bounded_solve(payload, method)
            if answer != entry["expected"]:
                raise ValueError(f"{entry['window']}/{entry['prefix']} {method}: {answer}, expected {entry['expected']}")
        answers[entry["expected"]] += 1
        if (i + 1) % 25 == 0:
            print(f"{i + 1}/{len(rows)} pairs", flush=True)
    print(f"PASS: {len(rows)} standalone pairs, both methods; "
          f"{answers['SAT']} SAT and {answers['UNSAT']} UNSAT.")


if __name__ == "__main__":
    main()

