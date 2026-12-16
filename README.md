# QA-Pipeline

Retrieval augmented extractive question answering pipeline. A summarization step, implemented as retrieval over a ChromaDB vectorstore, reduces long contexts before passing them to a BERT family extractive QA model, avoiding the 512 token limit these models impose.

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

The service level objective is a p95 latency of at most 7,879 ms at 8.0 requests per second, with every configuration on the same 48 core node. The four variants are one deployment each. The embedding stage is all-MiniLM-L6-v2 or bge-small-en-v1.5, and the QA stage is tinyroberta-squad2 or roberta-base-squad2. Every replica uses 3 cores.

### Setup

The cluster is a single node k3s installation with the images `qa-embed`, `qa-qa` and `qa-loadgen` imported into it. The model registry is on port 9000 of the node. Install the monitoring stack and the four deployments once.

```
bash k8s/install_monitoring.sh
bash k8s/deploy.sh
```

### Run everything

```
make m3
```

This builds the load generator image, loads the Grafana dashboard, runs the three experiments of T4 and regenerates every figure. The three experiments are the optimizer, the static bge-small-en-v1.5 with roberta-base-squad2 configuration and the static all-MiniLM-L6-v2 with tinyroberta-squad2 configuration. Each run lasts 10 minutes, and the whole target takes about 45 minutes.

The experiments use one ramp trace with Poisson arrivals and a fixed seed. The rate starts at 0.2 times C1, rises to the peak P during the first 5 minutes and falls back during the last 5 minutes. C1 is the throughput of bge-small-en-v1.5 with roberta-base-squad2 at one replica per stage, and P is the larger of 3 times C1 and 8.0. The controller uses a budget of 30 cores, which is set in `loadgen/controller.py`.

| Target | What it does |
|---|---|
| `make m3` | Image, dashboard, the three T4 runs, figures |
| `make b1` | The three runs on the bursty trace with four spikes |
| `make b2` | The optimizer run with the switch from HotpotQA to QASPER questions |
| `make extra` | The three runs with a peak of 14 requests per second |
| `make figures` | Rebuilds the figures from the saved results |

Before `make b2`, build the QASPER question pool from the QASPER development file.

```
python3 loadgen/qasper_pool.py qasper-dev-v0.3.json results/chameleonTACC/qasper_pool.jsonl
```

### Single steps

```
bash scripts/t1/t1_scaling_demo.sh embed 2.0
bash scripts/t1/t1_reconfig_time.sh embed
bash scripts/t1/t1_switch_demo.sh
python3 loadgen/t2.py
python3 loadgen/controller.py 600
python3 loadgen/t4.py optimizer
```

The T1 scripts show the per pod request counts while scaling from 1 to 3 replicas, the reconfiguration times and the switch between variants. T2 finds the maximum throughput within the objective for each variant and appends it to the profile file, and finished entries are skipped when it is started again. The controller loop runs alone with the number of seconds as its argument. Its decisions are written to `results/m3/t4/t3_decisions.jsonl`. The argument of `t4.py` is `optimizer`, `static_bge` or `static_minilm`, and the environment variable `TRACE` selects `bursty` or `drift` instead of the ramp.

### Dashboard

Open an SSH tunnel to the Grafana port of the node, then open http://localhost:3000.

```
ssh -i KEY.pem -L 3000:localhost:30300 cc@NODE_IP
```

The dashboard "QA pipeline load adaptive optimizer" shows the offered load, the p95 latency of each stage with the objective, the ready replicas of each deployment and the cores in use. The dashboard "QA pipeline stages" belongs to Milestone 2. The Grafana login is set in `k8s/monitoring-values.yaml`.

## Pipeline

Stage 1 splits each context into chunks, embeds the chunks with a sentence transformer, stores them in ChromaDB and retrieves the chunks nearest to the question. Stage 2 packs the question and the retrieved chunks into one 512 token window, and the QA model returns an answer span with a confidence score.

Search methods are single pass and two hop. Chunking methods are recursive and semantic, with chunk sizes of 64, 128 and 256 tokens.

## Evaluation

Each configuration is scored with exact match, F1, answer in window rate and supporting sentence recall. Answer in window is the share of questions whose gold answer is in the text given to the QA model. Supporting sentence recall is the share of supporting sentences that are fully in that text.

Four assertions check each answer. A1 requires a non empty answer, A2 at most 15 words, A3 a year or month for when questions and a number for how many questions, and A4 a confidence above a threshold. The A4 threshold is chosen for each QA model on the development questions.

## Dataset

HotpotQA (Wikipedia paragraphs, multi hop questions). The yes and no questions are removed, and the rest are shuffled with a fixed seed and split into 300 development questions, 1,000 test questions and a load pool. The development questions select the best k and the A4 thresholds, and the test questions give the reported results.

## Models

Embedding models are all-MiniLM-L6-v2, all-MiniLM-L12-v2, all-mpnet-base-v2 and bge-small-en-v1.5. QA models are tinyroberta-squad2, distilbert-base-cased-distilled-squad, roberta-base-squad2 and bert-large-uncased-whole-word-masking-finetuned-squad.

## Milestones 1 and 2

### Notebook

Everything for Milestone 1 is in `notebooks/qa_pipeline.ipynb`.

```
docker build -t qa-pipeline .
docker run -p 8888:8888 -v "$(pwd)/results:/app/results" qa-pipeline
```

Open the notebook in Jupyter and run all cells in order. The notebook runs the development experiments, sets the A4 thresholds, selects the best k for each configuration and then runs the test questions. To try it on a small sample first, set `QUICK = True` in the experiment cells.

The last cell uploads the model variants to the registry, a RustFS bucket that is S3 compatible. It connects to `172.17.0.1:9000` by default, and `MINIO_ENDPOINT` changes the address.

### Services on Kubernetes

The pipeline runs as two services, one for embedding and one for question answering, in the namespace `qa`. The monitoring stack runs in the namespace `monitoring`. Scaling a stage is a script. For example, this sets 4 replicas for each stage.

```
bash k8s/scale.sh embed 4
bash k8s/scale.sh qa 4
```

The Milestone 2 report is built by `scripts/m2/run_profile.sh`. With no argument it builds every table and plot from the saved results in `results/chameleonTACC/` in seconds. The argument `t7` runs the end to end configurations and the gold input ablation first, and `full` deploys the services and runs the whole profiling sweep. Two demos run on the deployed services.

```
bash scripts/m2/run_demo.sh 5
bash scripts/m2/run_scaling_demo.sh 4.0
```

The first sends question number 5 through both services. The second runs the load test with 1 replica and then with 4 replicas of each service. The load generator alone runs with `bash scripts/load_demo.sh 8.0 120`, which prints p50, p95 and the achieved request rate.

### Service level objective

A run meets the objective when 95 out of 100 requests finish in under 7,879 ms at 8.0 requests per second, and at most 1 percent of requests fail. These numbers come from a reference setup (all-MiniLM-L6-v2 with tinyroberta-squad2, 1 replica with 1 core per stage). The time limit is 2 times its latency and the rate is 4 times its throughput. The values are in `results/chameleonTACC/sla.json`.

### Results

The Milestone 2 results were run on a bare metal node at Chameleon CHI@TACC with 48 cores and 187 GB of memory, and they are in `results/chameleonTACC/`. The test table is `results/chameleonTACC/test/test_report.csv` and the profiling and end to end tables are in `results/chameleonTACC/report/`.

The profiling sweep covers 96 runs, 48 for each stage. The end to end runs cover 29 configurations and 9 of them meet the objective. The best configuration is bge-small-en-v1.5 with roberta-base-squad2 on 36 cores. It reaches an F1 of 0.558 with a p95 of 6,059 ms at 8.0 requests per second.

## Team

Roberto Herrera, Bach Nguyen