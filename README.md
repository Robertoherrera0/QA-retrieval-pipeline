# QA-Pipeline

Retrieval-augmented extractive question answering pipeline. A summarization step, implemented as retrieval over a ChromaDB vectorstore, reduces long contexts before passing them to a BERT-family extractive QA model, avoiding the 512 token limit these models impose.

## Entry point

`run_profile.sh` builds the report and runs the experiments behind it. It takes one argument.

    bash run_profile.sh
    bash run_profile.sh t7
    bash run_profile.sh full

With no argument it builds every table and plot from the saved results in `results/chameleonTACC/`, which takes seconds and needs no cluster. The argument `t7` runs the end to end configurations and the gold input ablation, then builds the report. The argument `full` deploys the services, calibrates the SLA, runs the whole profiling sweep, runs the `t7` step and builds the report. These two need a Kubernetes cluster with `kubectl` access. Our runs used a single k3s node on Chameleon CHI@TACC.

Two demos run on the deployed services.

    bash run_demo.sh
    bash run_scaling_demo.sh

`run_demo.sh` sends one question through both services. `run_scaling_demo.sh` runs the load test twice, first with 1 replica of each service and then with 4 replicas of each service. The two runs show how more replicas change the p95 latency.

For example, this sends question number 5 through the services and then runs the scaling demo at 4 requests per second.

    bash run_demo.sh 5
    bash run_scaling_demo.sh 4.0

## Repository

- `services/` has the embedding and QA services.
- `k8s/` has the Kubernetes manifests (`deployments.yaml`), the Prometheus configuration (`monitoring-values.yaml` and `servicemonitors.yaml`) and the Grafana dashboard (`dashboard.json`).
- `loadgen/` has the load generator.
- `results/chameleonTACC/report/` has the profiling table (`t6_profiling.csv`), the end to end table (`t7_end_to_end.csv`) and the plots (`accuracy_vs_p95.png`, `accuracy_vs_throughput.png` and `pareto_cost_accuracy.png`).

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

## How to run

Everything is in `qa_pipeline.ipynb`.

    docker build -t qa-pipeline .
    docker run -p 8888:8888 -v "$(pwd)/results:/app/results" qa-pipeline

Open the notebook in Jupyter and run all cells in order. The notebook runs the development experiments, sets the A4 thresholds, selects the best k for each configuration and then runs the test questions. To try it on a small sample first, set `QUICK = True` in the experiment cells.

The last cell uploads the model variants to the registry, a RustFS bucket that is S3 compatible. It connects to `172.17.0.1:9000` by default, and `MINIO_ENDPOINT` changes the address.

## Services on Kubernetes

The pipeline also runs as two services on Kubernetes, one for embedding and one for question answering. Each service scales with more replicas and more cores.

### Deploy

The services run in the namespace `qa` and the monitoring stack runs in the namespace `monitoring`.

    bash k8s/install_monitoring.sh
    bash k8s/deploy.sh

Scaling a stage is a script. For example, this sets 4 replicas for each stage.

    bash k8s/scale.sh embed 4
    bash k8s/scale.sh qa 4

### Load test

Run the load generator at a request rate for a number of seconds. The default rate is 8.0 requests per second.

    bash run_load_demo.sh 8.0 120

The script prints p50, p95 and the achieved request rate. Grafana shows the same run live.

    kubectl -n monitoring port-forward deploy/monitoring-grafana 3000:3000

Then open http://localhost:3000 and the dashboard "QA pipeline stages".

### SLA

A run meets the SLA when 95 out of 100 requests finish in under 7,879 ms at 8.0 requests per second, and at most 1 percent of requests fail. These numbers come from a reference setup (all-MiniLM-L6-v2 with tinyroberta-squad2, 1 replica with 1 core per stage). The time limit is 2 times its latency and the rate is 4 times its throughput. The values are in `results/chameleonTACC/sla.json`.

## Results

All results were run on a bare metal node at Chameleon CHI@TACC with 48 cores and 187 GB of memory, and they are in `results/chameleonTACC/`. The test table is `results/chameleonTACC/test/test_report.csv` and the profiling and end to end tables are in `results/chameleonTACC/report/`.

The profiling sweep covers 96 runs, 48 for each stage. The end to end runs cover 29 configurations and 9 of them meet the SLA.

The recommended configuration is bge-small-en-v1.5 with roberta-base-squad2 on 36 cores. It reaches an F1 of 0.558 with a p95 of 6,059 ms at 8.0 requests per second.

## Team

Roberto Herrera, Bach Nguyen
