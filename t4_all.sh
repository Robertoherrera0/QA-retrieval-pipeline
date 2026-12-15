#!/usr/bin/env bash
cd "$(dirname "$0")"
export KUBECONFIG=$HOME/.kube/config
while [ "$(grep -c '"kind": "final"' results/chameleonTACC/t2_profile.jsonl)" -lt 9 ]; do sleep 60; done
sleep 120
sudo docker build -t qa-loadgen -f loadgen/Dockerfile.loadgen . && sudo docker save qa-loadgen:latest | sudo k3s ctr images import -
for mode in optimizer static_bge static_minilm; do
  python3 loadgen/t4.py $mode >> results/t4_all.log 2>&1
  sleep 60
done
