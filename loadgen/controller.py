import json
import math
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

M3 = Path(__file__).resolve().parent.parent / "results" / "m3"
PROFILE = M3 / "t2" / "t2_profile.jsonl"
DECISIONS = M3 / "t4" / "t3_decisions.jsonl"
DECISIONS.parent.mkdir(parents=True, exist_ok=True)
PROM = ("/api/v1/namespaces/monitoring/services/"
        "monitoring-kube-prometheus-prometheus:9090/proxy/api/v1/query_range")
QUERY = 'sum(rate(requests_total{stage="embedding"}[15s]))'
CORES, BUDGET, INTERVAL, DRAIN = 3, 30, 20, 20
NODE_SLOTS = 15
CONFIGS = [("bge", "roberta", 0.558), ("minilm", "roberta", 0.469), ("minilm", "tiny", 0.410)]
SCALED = {"embed": "bge", "qa": "roberta"}


def kube(*args):
    return subprocess.run(["kubectl", *args], check=True, capture_output=True, text=True).stdout


def capacity():
    thr, raw = {}, {}
    for line in PROFILE.read_text().splitlines():
        r = json.loads(line)
        if r.get("kind") != "final" or r["key"].startswith("pair"):
            continue
        name, count = r["key"].split("_")
        stage, variant = name.split("-")
        if count == "x1":
            thr[(stage, variant)] = r["max_rps"]
        else:
            raw[(stage, int(count[1:]))] = r["max_rps"]
    eff = {}
    for stage in SCALED:
        eff[(stage, 2)], eff[(stage, 4)] = (
            (raw[(stage, n)] / (n * thr[(stage, SCALED[stage])]) if raw.get((stage, n)) else 0.5)
            for n in (2, 4))
    return {"thr": thr, "eff": eff}


def cap_n(cap, stage, variant, n):
    e2, e4 = cap["eff"][(stage, 2)], cap["eff"][(stage, 4)]
    eff = 1.0 if n <= 1 else e2 if n == 2 else (e2 + e4) / 2 if n == 3 else e4
    return n * cap["thr"][(stage, variant)] * eff


def size(cap, stage, variant, rate):
    n = 1
    while cap_n(cap, stage, variant, n) < rate and n < BUDGET // CORES:
        n += 1
    return n


def recent_rate():
    end = time.time()
    url = f"{PROM}?query={quote(QUERY)}&start={end - 60}&end={end}&step=5"
    result = json.loads(kube("get", "--raw", url))["data"]["result"]
    values = [float(v[1]) for series in result for v in series["values"]]
    values = [v for v in values if not math.isnan(v)]
    return max(values) if values else 0.0


def plan(rate, cap):
    for e, q, _ in CONFIGS:
        ne, nq = size(cap, "embed", e, rate), size(cap, "qa", q, rate)
        if (ne + nq) * CORES <= BUDGET:
            return e, q, ne, nq
    e, q, _ = CONFIGS[-1]
    slots = BUDGET // CORES
    best = max(range(1, slots), key=lambda n: min(cap_n(cap, "embed", e, n),
                                                  cap_n(cap, "qa", q, slots - n)))
    return e, q, best, slots - best


def state():
    out = {}
    for stage in ("embed", "qa"):
        variant = kube("-n", "qa", "get", "svc", stage, "-o", "jsonpath={.spec.selector.variant}")
        n = kube("-n", "qa", "get", "deploy", f"{stage}-{variant}", "-o", "jsonpath={.spec.replicas}")
        out[stage] = (variant, int(n))
    return out


def pods():
    items = json.loads(kube("-n", "qa", "get", "deploy", "-o", "json"))["items"]
    return sum(d["spec"]["replicas"] for d in items)


def apply_stage(stage, variant, n, old):
    name = f"{stage}-{variant}"
    have = int(kube("-n", "qa", "get", "deploy", name, "-o", "jsonpath={.spec.replicas}"))
    first = min(n, have + NODE_SLOTS - pods())
    kube("-n", "qa", "scale", f"deploy/{name}", f"--replicas={first}")
    kube("-n", "qa", "rollout", "status", f"deploy/{name}", "--timeout=300s")
    if old != variant:
        kube("-n", "qa", "patch", "svc", stage, "-p",
             json.dumps({"spec": {"selector": {"variant": variant}}}))
        time.sleep(DRAIN)
        kube("-n", "qa", "scale", f"deploy/{stage}-{old}", "--replicas=0")
    if first < n:
        kube("-n", "qa", "scale", f"deploy/{name}", f"--replicas={n}")
        kube("-n", "qa", "rollout", "status", f"deploy/{name}", "--timeout=300s")


def main():
    cap = capacity()
    total = float(sys.argv[1]) if len(sys.argv) > 1 else float("inf")
    began, lower, first = time.time(), 0, True
    while time.time() - began < total:
        tick = time.time()
        raw = recent_rate()
        pred = raw * 1.2
        want = plan(pred, cap)
        cur = state()
        have = (cur["embed"][0], cur["qa"][0], cur["embed"][1], cur["qa"][1])
        serves = min(cap_n(cap, "embed", cur["embed"][0], cur["embed"][1]),
                     cap_n(cap, "qa", cur["qa"][0], cur["qa"][1]))
        action = "hold"
        if want != have:
            lower = lower + 1 if pred <= serves else 0
            if first or pred > serves or lower >= 2:
                action = "apply"
        else:
            lower = 0
        record = {"t": round(tick - began), "rate": raw, "pred": pred, "serves": serves,
                  "have": have, "want": want, "action": action,
                  "switch": want[:2] != have[:2]}
        with open(DECISIONS, "a") as f:
            f.write(json.dumps(record) + "\n")
        print(record, flush=True)
        if action == "apply":
            for stage, variant, n in (("embed", want[0], want[2]), ("qa", want[1], want[3])):
                apply_stage(stage, variant, n, cur[stage][0])
            lower = 0
        first = False
        time.sleep(max(0, tick + INTERVAL - time.time()))


if __name__ == "__main__":
    main()
