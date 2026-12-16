#!/usr/bin/env bash
cd "$(dirname "$0")/../.."
mkdir -p results/m3/t1
OUT=results/m3/t1/t1_switch.csv
EVENTS=results/m3/t1/t1_switch_events.txt
echo "time_s,pod,requests_ok" > $OUT
echo "$(date +%T) load started" > $EVENTS
bash scripts/load_demo.sh 1.0 300 > results/m3/t1/t1_switch_load.txt &
LOAD=$!
( sleep 40; bash k8s/switch.sh embed bge >> $EVENTS 2>&1; sleep 20; bash k8s/switch.sh qa roberta >> $EVENTS 2>&1 ) &
START=$(date +%s)
while kill -0 $LOAD 2>/dev/null; do
  NOW=$(( $(date +%s) - START ))
  for pod in $(kubectl -n qa get pods -l 'stage in (embed,qa)' -o jsonpath='{.items[*].metadata.name}'); do
    n=$(kubectl get --raw /api/v1/namespaces/qa/pods/$pod:8000/proxy/metrics 2>/dev/null | grep '^requests_total{' | grep 'status="ok"' | awk '{print $2}')
    [ -n "$n" ] && echo "$NOW,$pod,$n" >> $OUT
  done
  sleep 10
done
wait
cp results/chameleonTACC/loadruns/demo_load.json results/m3/t1/t1_switch_load.json
cat results/m3/t1/t1_switch_load.txt
python3 -c "import json; d=json.load(open('results/m3/t1/t1_switch_load.json')); print('sent', d['sent'], 'failed', d['failed'])"
cat $EVENTS
