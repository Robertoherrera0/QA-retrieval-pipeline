import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import controller
from harness import M3, RESULTS

REPO = Path(__file__).resolve().parent.parent
SLA = json.loads((RESULTS / "sla.json").read_text())
SLO, K, SEARCH = SLA["SLO_ms"], SLA["reference"]["k"], SLA["reference"]["search"]
CORES, SECONDS, SEED = 3, 600, 8001
VARIANTS = {"embed": ["minilm", "bge"], "qa": ["tiny", "roberta"]}
STATIC = {"static_bge": ("bge", "roberta"), "static_minilm": ("minilm", "tiny")}


def sh(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, stdout=subprocess.DEVNULL)


def set_stage(stage, active, replicas):
    for v in VARIANTS[stage]:
        if v != active:
            sh("kubectl", "-n", "qa", "scale", f"deploy/{stage}-{v}", "--replicas=0")
    sh("bash", REPO / "k8s" / "configure.sh", f"{stage}-{active}", replicas, CORES)
    sh("kubectl", "-n", "qa", "patch", "svc", stage, "-p",
       json.dumps({"spec": {"selector": {"variant": active}}}))


def pair_rate():
    for line in (M3 / "t2" / "t2_profile.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("kind") == "final" and r["key"] == "pair_bge_roberta_x1":
            return r["max_rps"]


def sample(stop, path, began):
    with open(path, "w") as f:
        f.write("t,embed,qa,cores\n")
        while not stop.is_set():
            deploys = json.loads(controller.kube("-n", "qa", "get", "deploy", "-o", "json"))["items"]
            cores = sum(d["status"].get("readyReplicas") or 0 for d in deploys) * CORES
            svcs = json.loads(controller.kube("-n", "qa", "get", "svc", "embed", "qa", "-o", "json"))["items"]
            active = {s["metadata"]["name"]: s["spec"]["selector"]["variant"] for s in svcs}
            f.write(f"{round(time.time() - began)},{active['embed']},{active['qa']},{cores}\n")
            f.flush()
            stop.wait(5)


def load(tag, trace_args):
    command = [
        "python", "loadgen.py",
        "--embed", "dns:///embed.qa.svc.cluster.local:50051",
        "--qa", "dns:///qa.qa.svc.cluster.local:50051",
        "--pool", "/data/testslice.jsonl", *trace_args,
        "--duration", str(SECONDS), "--warmup", "0", "--k", str(K), "--search", SEARCH,
        "--seed", str(SEED), "--slo-ms", str(SLO), "--out", f"/data/loadruns/{tag}.json",
    ]
    name = "loadgen-" + tag.replace("_", "-")
    overrides = {"spec": {
        "containers": [{
            "name": name, "image": "qa-loadgen:latest", "imagePullPolicy": "Never",
            "ports": [{"name": "metrics", "containerPort": 9100}],
            "env": [{"name": "GRPC_DNS_RESOLVER", "value": "native"}],
            "command": command,
            "volumeMounts": [{"name": "data", "mountPath": "/data"}],
        }],
        "volumes": [{"name": "data", "hostPath": {"path": str(RESULTS)}}],
    }}
    sh("kubectl", "-n", "qa", "delete", "pod", name, "--ignore-not-found")
    sh("kubectl", "-n", "qa", "run", name, "--rm", "-i", "--quiet", "--restart=Never",
       "--image=qa-loadgen:latest", "--image-pull-policy=Never", "--labels=app=loadgen", "--overrides=" + json.dumps(overrides))
    return json.loads((RESULTS / "loadruns" / f"{tag}.json").read_text())


def spike_starts():
    rng = random.Random(SEED)
    return ",".join(str(round(150 * k + rng.uniform(10, 80), 1)) for k in range(4))


def trace(kind, c1, peak):
    if kind == "bursty":
        return "_bursty", ["--low", str(round(0.3 * c1, 3)), "--peak", str(round(peak, 3)),
                           "--spikes", spike_starts()]
    if kind == "drift":
        return "_drift", ["--rate", str(round(0.5 * c1, 3)), "--pool2", "/data/qasper_pool.jsonl",
                          "--switch-at", str(SECONDS / 2)]
    return "", ["--low", str(round(0.2 * c1, 3)), "--peak", str(round(peak, 3))]


def static_size(cap, e, q, peak):
    ne, nq = controller.size(cap, "embed", e, peak), controller.size(cap, "qa", q, peak)
    slots = controller.BUDGET // CORES
    if ne + nq <= slots:
        return ne, nq
    best = max(range(1, slots), key=lambda n: min(controller.cap_n(cap, "embed", e, n),
                                                  controller.cap_n(cap, "qa", q, slots - n)))
    return best, slots - best


def main(mode):
    kind = os.environ.get("TRACE", "ramp")
    if kind == "drift" and mode != "optimizer":
        sys.exit("the drift trace runs with the optimizer only")
    cap = controller.capacity()
    c1 = pair_rate()
    custom = "PEAK" in os.environ
    peak = float(os.environ["PEAK"]) if custom else max(3 * c1, 8.0)
    if mode == "optimizer":
        set_stage("embed", "minilm", 1)
        set_stage("qa", "tiny", 1)
        controller.DECISIONS.unlink(missing_ok=True)
    else:
        e, q = STATIC[mode]
        ne, nq = static_size(cap, e, q, peak)
        print(mode, "replicas", ne, nq, "cores", (ne + nq) * CORES, flush=True)
        set_stage("embed", e, ne)
        set_stage("qa", q, nq)
    time.sleep(30)
    suffix, trace_args = trace(kind, c1, peak)
    tag = f"t4_{mode}" + (f"_p{round(peak)}" if custom else "") + suffix
    csv = M3 / "t4" / f"{tag}_cores.csv"
    stop, began = threading.Event(), time.time()
    thread = threading.Thread(target=sample, args=(stop, csv, began))
    thread.start()
    ctl = None
    if mode == "optimizer":
        ctl = subprocess.Popen([sys.executable, str(REPO / "loadgen" / "controller.py"), str(SECONDS + 60)],
                               stdout=open(M3 / "t4" / f"{tag}_controller.log", "w"),
                               stderr=subprocess.STDOUT)
    result = load(tag, trace_args)
    stop.set()
    thread.join()
    if ctl:
        ctl.terminate()
    rows = [line.split(",") for line in csv.read_text().splitlines()[1:]]
    rows = [(int(t), int(c)) for t, _, _, c in rows if int(t) <= SECONDS]
    core_seconds = sum(c * (rows[i + 1][0] - t) for i, (t, c) in enumerate(rows[:-1]))
    applies = switches = 0
    if mode == "optimizer":
        for line in controller.DECISIONS.read_text().splitlines():
            r = json.loads(line)
            applies += r["action"] == "apply"
            switches += r["action"] == "apply" and r["switch"]
    summary = {"mode": mode, "trace": kind, "peak": peak, "sent": result["sent"],
               "failed": result["failed"], "slo_attainment": result["slo_attainment"],
               "p95_ms": result["p95_ms"], "f1": result["f1"], "core_seconds": core_seconds,
               "reconfigurations": applies, "variant_switches": switches}
    (M3 / "t4" / f"{tag}_summary.json").write_text(json.dumps(summary, indent=2))
    print(summary, flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
