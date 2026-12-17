# QA-Pipeline

Retrieval augmented extractive question answering pipeline. BERT family extractive QA models can only read 512 tokens, so a summarization step first retrieves the chunks of a long context that are closest to the question from a ChromaDB vectorstore, and only these chunks are passed to the QA model.

The project has three parts. Milestone 1 is the pipeline and its evaluation, Milestone 2 deploys it as two services on Kubernetes and profiles it, and Milestone 3 adds a load adaptive controller that switches models and replica counts while the request rate changes.

## Repository

| Folder | Content |
|---|---|
| `services/` | Embedding and QA services (gRPC) |
| `k8s/` | Deployments, Prometheus and Grafana configuration, scale and switch scripts |
| `loadgen/` | Load generator, profiling (T2), controller (T3), experiments (T4, B1, B2) and plots |
| `scripts/` | Demo scripts for Milestone 2 (`m2/`) and Milestone 3 task T1 (`t1/`), and the shared `load_demo.sh` |
| `notebooks/` | Milestone 1 notebooks |
| `results/m3/` | All Milestone 3 results |
| `results/chameleonTACC/` | Milestone 2 results, the request pools and the per request load files |
| `results/laptopRH/` | Milestone 1 results |

## Milestone 3

| Task | Code | Results |
|---|---|---|
| T1 reconfigurable deployment | `k8s/variants.yaml`, `k8s/switch.sh`, `scripts/t1/` | `results/m3/t1/` |
| T2 profiling | `loadgen/t2.py` | `results/m3/t2/t2_profile.jsonl` |
| T3 rule based controller | `loadgen/controller.py` | `results/m3/t4/t3_decisions*.jsonl` |
| T4 evaluation on a ramp trace | `loadgen/t4.py`, `loadgen/plots.py` | `results/m3/t4/`, `results/m3/figures/` |
| B1 bursty trace | `make b1` | `results/m3/t4/t4_*_bursty_*` |
| B2 question drift | `make b2`, `loadgen/qasper_pool.py` | `results/m3/t4/t4_optimizer_drift_*` |

The Milestone 3 runs were done on a bare metal node at Chameleon CHI@UC. The service level objective is a p95 latency of at most 7,879 ms at 8.0 requests per second, with every configuration on the same 48 core node. The four variants are one deployment each. The embedding stage is all-MiniLM-L6-v2 or bge-small-en-v1.5, and the QA stage is tinyroberta-squad2 or roberta-base-squad2. Every replica uses 3 cores.

### Setup

The monitoring stack and the four deployments are to be installed once.

```
bash k8s/install_monitoring.sh
bash k8s/deploy.sh
```

### Run everything

```
make m3
```

This builds the load generator image, loads the Grafana dashboard, runs the three experiments of T4 and regenerates every figure. The three experiments are the optimizer, the static bge-small-en-v1.5 with roberta-base-squad2 configuration and the static all-MiniLM-L6-v2 with tinyroberta-squad2 configuration. Each run lasts 10 minutes, and the whole target takes about 45 minutes.

| Target | What it does |
|---|---|
| `make m3` | Image, dashboard, the three T4 runs, figures |
| `make b1` | The three runs on the bursty trace with four spikes |
| `make b2` | The optimizer run with the switch from HotpotQA to QASPER questions. The QASPER file is downloaded and converted on the first run. |
| `make figures` | Rebuilds the figures from the saved results |

### Single steps

`make m3` runs T4. T1 and T2 have their own commands.

### Single steps

`make m3` runs T4. T1 and T2 have their own commands.

| Task | Command | Arguments |
|---|---|---|
| T1 scaling from 1 to 3 replicas | `bash scripts/t1/t1_scaling_demo.sh embed-bge 2.0` | The deployment to scale (`embed-minilm`, `embed-bge`, `qa-tiny` or `qa-roberta`), and the request rate in requests per second |
| T1 reconfiguration times | `bash scripts/t1/t1_reconfig_time.sh embed` | The stage, `embed` or `qa` |
| T1 switch between variants | `bash scripts/t1/t1_switch_demo.sh` | None |
| T2 profiling | `python3 loadgen/t2.py` | None |

### Dashboard

Grafana runs on the node and is reached through an SSH tunnel. In the command, KEY.pem is the SSH key of the node and NODE_IP is its address. After the tunnel is open, Grafana is at http://localhost:3000. The user is admin and the password is the adminPassword in `k8s/monitoring-values.yaml`.

```
ssh -i KEY.pem -L 3000:localhost:30300 cc@NODE_IP
```

The dashboard "QA pipeline load adaptive optimizer" shows the offered load, the p95 latency of each stage with the objective, the ready replicas of each deployment and the cores in use. The dashboard "QA pipeline stages" belongs to Milestone 2.

## Pipeline

Stage 1 splits each context into chunks, embeds the chunks with a sentence transformer, stores them in ChromaDB and retrieves the chunks nearest to the question. Stage 2 packs the question and the retrieved chunks into one 512 token window, and the QA model returns an answer span with a confidence score.

## Evaluation

Each configuration is scored with exact match, F1, answer in window rate and supporting sentence recall. Answer in window is the share of questions whose gold answer is in the text given to the QA model. Supporting sentence recall is the share of supporting sentences that are fully in that text.

Four assertions check each answer, and the fourth one uses a confidence threshold that is chosen for each QA model on the development questions.

## Dataset

HotpotQA (Wikipedia paragraphs). The yes and no questions are removed, and the rest are shuffled with a fixed seed and split into 300 development questions, 1,000 test questions and a load pool. The development questions select the best k and the confidence thresholds, and the test questions give the reported results. B2 also uses QASPER (questions about full scientific papers), which are about 4 times longer than the HotpotQA contexts.

## Models

Embedding models are all-MiniLM-L6-v2, all-MiniLM-L12-v2, all-mpnet-base-v2 and bge-small-en-v1.5. QA models are tinyroberta-squad2, distilbert-base-cased-distilled-squad, roberta-base-squad2 and bert-large-uncased-whole-word-masking-finetuned-squad.

## Milestones 1 and 2

Everything for Milestone 1 is in `notebooks/qa_pipeline.ipynb`.

```
docker build -t qa-pipeline .
docker run -p 8888:8888 -v "$(pwd)/results:/app/results" qa-pipeline
```

Open the notebook in Jupyter and run all cells in order. The last cell uploads the model variants to the registry, a RustFS bucket that is S3 compatible. It connects to `172.17.0.1:9000` by default.

The Milestone 2 report is built by `scripts/m2/run_profile.sh`. With no argument it builds every table and plot from the saved results. The argument `t7` runs the end to end configurations first, and `full` deploys the services and runs the whole profiling sweep. Two demos run on the deployed services.

```
bash scripts/m2/run_demo.sh 5
bash scripts/m2/run_scaling_demo.sh 4.0
```

The first sends question number 5 through both services, and the second runs the load test with 1 replica and then with 4 replicas of each service. The Milestone 2 tables and plots are in `results/chameleonTACC/report/`, and the values of the objective are in `results/chameleonTACC/sla.json`.

## Team

Roberto Herrera, Bach Nguyen