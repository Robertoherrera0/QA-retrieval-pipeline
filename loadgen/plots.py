import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

RESULTS = Path(__file__).resolve().parent.parent / "results" / "chameleonTACC"
FIGURES = RESULTS.parent / "figures"
SLO = json.loads((RESULTS / "sla.json").read_text())["SLO_ms"]
TIMEOUT_MS = 30000
LEVEL = {("minilm", "tiny"): 0, ("minilm", "roberta"): 1, ("bge", "roberta"): 2}
NAMES = ["MiniLM + tinyroberta", "MiniLM + roberta-base", "bge-small + roberta-base"]


def read_requests(tag):
    path = RESULTS / "loadruns" / f"{tag}.requests.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    due = np.array([r["due"] for r in rows])
    latency = np.array([r["e2e_ms"] if r["ok"] else TIMEOUT_MS for r in rows])
    return due, latency


def read_cores(tag):
    with open(RESULTS / f"{tag}_cores.csv") as f:
        rows = list(csv.DictReader(f))
    t = np.array([int(r["t"]) for r in rows])
    level = np.array([LEVEL.get((r["embed"], r["qa"]), np.nan) for r in rows])
    cores = np.array([int(r["cores"]) for r in rows])
    return t, level, cores


def rolling_p95(due, latency, end, window=30, step=5):
    grid = np.arange(step, end + 1, step)
    p95 = []
    for t in grid:
        chosen = latency[(due > t - window) & (due <= t)]
        p95.append(np.percentile(chosen, 95) if len(chosen) >= 5 else np.nan)
    return grid, np.array(p95)


def plot_run(tag):
    summary = json.loads((RESULTS / f"{tag}_summary.json").read_text())
    due, latency = read_requests(tag)
    t, level, cores = read_cores(tag)
    end = int(due.max()) + 1
    bins = np.arange(0, end + 10, 10)
    offered = np.histogram(due, bins=bins)[0] / 10
    grid, p95 = rolling_p95(due, latency, end)

    fig, axes = plt.subplots(4, 1, figsize=(7, 8), sharex=True)
    axes[0].step(bins[:-1] + 10, offered, where="post", color="tab:blue")
    axes[0].set_ylabel("Offered load (req/s)")
    axes[1].step(t, level, where="post", color="tab:green")
    axes[1].set_yticks(range(3))
    axes[1].set_yticklabels(NAMES, fontsize=7)
    axes[1].set_ylim(-0.3, 2.3)
    axes[1].set_ylabel("Active configuration")
    axes[2].plot(grid, p95, color="tab:red")
    axes[2].axhline(SLO, color="black", linestyle="--", linewidth=0.8, label="SLO")
    axes[2].set_ylabel("p95 latency (ms)")
    axes[2].legend(loc="upper left", fontsize=7)
    axes[3].step(t, cores, where="post", color="tab:purple")
    axes[3].set_ylabel("Cores in use")
    axes[3].set_xlabel("Time (s)")
    axes[3].set_xlim(0, end)
    for ax in axes:
        ax.grid(alpha=0.3)
    label = tag.replace("t4_", "").replace("_", " ")
    fig.suptitle(f"{label}, SLO attainment {summary['slo_attainment'] * 100:.2f}%", fontsize=10)
    fig.tight_layout()
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / f"{tag}.png", dpi=150)
    plt.close(fig)
    return summary


def main():
    rows = []
    for path in sorted(RESULTS.glob("t4_*_summary.json")):
        tag = path.name.replace("_summary.json", "")
        if not (RESULTS / "loadruns" / f"{tag}.requests.jsonl").exists():
            continue
        s = plot_run(tag)
        rows.append([tag, s["peak"], round(s["slo_attainment"] * 100, 2), round(s["f1"], 3),
                     s["core_seconds"], s["reconfigurations"]])
    with open(FIGURES / "t4_table.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run", "peak_rps", "slo_attainment_pct", "f1", "core_seconds", "reconfigurations"])
        w.writerows(rows)
    for row in rows:
        print(*row)


if __name__ == "__main__":
    main()
