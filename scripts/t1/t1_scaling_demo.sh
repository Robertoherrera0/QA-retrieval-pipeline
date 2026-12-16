#!/usr/bin/env bash
cd "$(dirname "$0")/../.."
mkdir -p results/m3/t1
DEP="${1:-embed-bge}"
RATE="${2:-2.0}"
STAGE="${DEP%%-*}"
VARIANT="${DEP#*-}"
OUT=results/m3/t1/t1_scaling_${DEP}.csv
EVENTS=results/m3/t1/t1_scaling_${DEP}_events.txt
kubectl -n qa patch svc $STAGE -p "{\"spec\":{\"selector\":{\"variant\":\"$VARIANT\"}}}"
kubectl -n qa scale deploy/$DEP --replicas=1
kubectl -n qa rollout status deploy/$DEP
sleep 20
echo "time_s,pod,requests_ok" > $OUT
: > $EVENTS
bash scripts/load_demo.sh $RATE 150 > results/m3/t1/t1_scaling_${DEP}_load.txt &
LOAD=$!
START=$(date +%s)
SCALED=0
while kill -0 $LOAD 2>/dev/null; do
  NOW=$(( $(date +%s) - START ))
  if [ $SCALED -eq 0 ] && [ $NOW -ge 40 ]; then
    kubectl -n qa scale deploy/$DEP --replicas=3
    echo "$NOW scaled $DEP to 3 replicas" >> $EVENTS
    SCALED=1
  fi
  for pod in $(kubectl -n qa get pods -l app=$DEP -o jsonpath='{.items[*].metadata.name}'); do
    n=$(kubectl get --raw /api/v1/namespaces/qa/pods/$pod:8000/proxy/metrics 2>/dev/null | grep '^requests_total{' | grep 'status="ok"' | awk '{print $2}')
    [ -n "$n" ] && echo "$NOW,$pod,$n" >> $OUT
  done
  sleep 10
done
wait $LOAD
cat results/m3/t1/t1_scaling_${DEP}_load.txt
cat $EVENTS
