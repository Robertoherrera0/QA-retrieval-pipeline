import json
import subprocess
import time
from pathlib import Path

from harness import M3, RESULTS, probe

REPO = Path(__file__).resolve().parent.parent
SLA = json.loads((RESULTS / "sla.json").read_text())
SLO, K, SEARCH = SLA["SLO_ms"], SLA["reference"]["k"], SLA["reference"]["search"]
LOG = M3 / "t2" / "t2_profile.jsonl"
LOG.parent.mkdir(parents=True, exist_ok=True)
CORES, SPARE = 3, 6
VARIANTS = {"embed": ["minilm", "bge"], "qa": ["tiny", "roberta"]}
CHEAP = {"embed": "minilm", "qa": "tiny"}
OTHER = {"embed": "qa", "qa": "embed"}


def sh(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, stdout=subprocess.DEVNULL)


def set_stage(stage, active, replicas):
    for v in VARIANTS[stage]:
        if v != active:
            sh("kubectl", "-n", "qa", "scale", f"deploy/{stage}-{v}", "--replicas=0")
    sh("bash", REPO / "k8s" / "configure.sh", f"{stage}-{active}", replicas, CORES)
    sh("kubectl", "-n", "qa", "patch", "svc", stage, "-p",
       json.dumps({"spec": {"selector": {"variant": active}}}))


def flush():
    for stage in VARIANTS:
        variant = subprocess.run(
            ["kubectl", "-n", "qa", "get", "svc", stage, "-o", "jsonpath={.spec.selector.variant}"],
            check=True, capture_output=True, text=True).stdout
        sh("kubectl", "-n", "qa", "rollout", "restart", f"deploy/{stage}-{variant}")
        sh("kubectl", "-n", "qa", "rollout", "status", f"deploy/{stage}-{variant}", "--timeout=300s")


def log(record):
    with open(LOG, "a") as f:
        f.write(json.dumps(record) + "\n")


def finished(key):
    if LOG.exists():
        for line in LOG.read_text().splitlines():
            r = json.loads(line)
            if r.get("kind") == "final" and r["key"] == key:
                return r


def run(key, rate, seconds):
    rate = round(rate, 2)
    tag = f"t2_{key}_{rate}_{int(time.time())}"
    r = probe(tag, rate, seconds, 0, K, SEARCH, SLO, warmup=seconds / 10,
              pool_name="testslice.jsonl")
    ok = r["p95_ms"] <= SLO
    log({"kind": "probe", "key": key, "rate": rate, "seconds": seconds, "ok": ok,
         **{n: r[n] for n in ("p50_ms", "p95_ms", "achieved_rps", "sent", "failed",
                              "slo_attainment", "f1")}})
    print(key, rate, seconds, "p95", round(r["p95_ms"]), "ok", ok, flush=True)
    if ok:
        time.sleep(30)
    else:
        flush()
    return ok


def find_max(key):
    hit = finished(key)
    if hit:
        return hit["max_rps"]
    lo, hi, rate = 0.0, None, 0.5
    while hi is None and rate <= 24:
        if run(key + "_scan", rate, 90):
            lo, rate = rate, rate * 1.6
        else:
            hi = rate
    best = lo if hi is None else 0.0
    for _ in range(4 if hi else 0):
        mid = (lo + hi) / 2 if lo else hi / 2
        if run(key, mid, 300):
            lo = best = mid
        else:
            hi = mid
    rate = (lo or hi or 1) * 0.8
    while best == 0.0 and rate > 0.1:
        best = rate if run(key, rate, 300) else 0.0
        rate *= 0.8
    log({"kind": "final", "key": key, "max_rps": best})
    return best


def main():
    thr = {}
    for stage in VARIANTS:
        for v in VARIANTS[stage]:
            key = f"{stage}-{v}_x1"
            if not finished(key):
                set_stage(OTHER[stage], CHEAP[OTHER[stage]], SPARE)
                set_stage(stage, v, 1)
            thr[(stage, v)] = find_max(key)
    for stage, v in [("embed", "bge"), ("qa", "roberta")]:
        set_stage(OTHER[stage], CHEAP[OTHER[stage]], SPARE)
        for n in (2, 4):
            key = f"{stage}-{v}_x{n}"
            if finished(key):
                continue
            set_stage(stage, v, n)
            got = None
            for frac in (1.0, 0.85, 0.7, 0.55):
                if run(key + f"_{int(frac * 100)}", frac * n * thr[(stage, v)], 300):
                    got = frac * n * thr[(stage, v)]
                    break
            log({"kind": "final", "key": key, "max_rps": got})
    if not finished("pair_bge_roberta_x1"):
        set_stage("embed", "bge", 1)
        set_stage("qa", "roberta", 1)
    print("C1", find_max("pair_bge_roberta_x1"), flush=True)


main()
