import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

M3 = Path(__file__).resolve().parent.parent / "results" / "m3"
BLUE, ORANGE = "tab:blue", "tab:orange"
VARIANTS = [("embed-minilm", "MiniLM-L6\n(embedding)", BLUE), ("embed-bge", "bge-small\n(embedding)", BLUE),
            ("qa-tiny", "tinyroberta\n(QA model)", ORANGE), ("qa-roberta", "roberta-base\n(QA model)", ORANGE)]
CONFIGS = [("MiniLM-L6 + tinyroberta", "embed-minilm", "qa-tiny", 0.410),
           ("MiniLM-L6 + roberta-base", "embed-minilm", "qa-roberta", 0.469),
           ("bge-small + roberta-base", "embed-bge", "qa-roberta", 0.558)]
OUT = M3 / "figures"

rates = {}
for line in (M3 / "t2" / "t2_profile.jsonl").read_text().splitlines():
    r = json.loads(line)
    if r.get("kind") == "final":
        rates[r["key"]] = r["max_rps"]
OUT.mkdir(parents=True, exist_ok=True)

fig, ax = plt.subplots(figsize=(6.5, 4.5))
bars = ax.bar([label for _, label, _ in VARIANTS], [rates[f"{k}_x1"] for k, _, _ in VARIANTS],
              color=[color for _, _, color in VARIANTS])
ax.bar_label(bars, fmt="%.2f")
ax.set_ylabel("Maximum throughput within the SLO (req/s)")
ax.margins(y=0.1)
ax.grid(axis="y", alpha=0.3)
fig.tight_layout()
fig.savefig(OUT / "t2_variants.png", dpi=150)

fig, ax = plt.subplots(figsize=(6.5, 4.5))
for name, embed, qa, f1 in CONFIGS:
    pair = rates["pair_bge_roberta_x1"] if embed == "embed-bge" else min(rates[f"{embed}_x1"], rates[f"{qa}_x1"])
    ax.scatter(pair, f1, s=70, color="black" if embed == "embed-bge" else "white", edgecolor="black", zorder=3)
    ax.annotate(name + ("\n(C1)" if embed == "embed-bge" else ""), (pair, f1),
                textcoords="offset points", xytext=(8, -4), fontsize=9)
ax.set_xlim(1.5, 5.0)
ax.set_ylim(0.39, 0.59)
ax.set_xlabel("Throughput per replica pair (req/s)")
ax.set_ylabel("F1 from Milestone 2")
ax.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(OUT / "t2_capacity.png", dpi=150)

COUNTS = [1, 2, 4]
fig, ax = plt.subplots(figsize=(6.5, 4.5))
width = 0.38
for shift, color, (key, label) in zip([-width / 2, width / 2], [BLUE, ORANGE],
                                      [("embed-bge", "bge-small (embedding)"), ("qa-roberta", "roberta-base (QA model)")]):
    bars = ax.bar([i + shift for i in range(len(COUNTS))], [rates[f"{key}_x{n}"] for n in COUNTS], width,
                  color=color, label=label)
    ax.bar_label(bars, fmt="%.2f")
ax.set_xticks(range(len(COUNTS)), COUNTS)
ax.set_xlabel("Replicas")
ax.set_ylabel("Maximum throughput within the SLO (req/s)")
ax.margins(y=0.1)
ax.grid(axis="y", alpha=0.3)
ax.legend()
fig.tight_layout()
fig.savefig(OUT / "t2_scaling.png", dpi=150)