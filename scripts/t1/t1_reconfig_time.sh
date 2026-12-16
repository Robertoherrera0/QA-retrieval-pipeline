#!/usr/bin/env bash
cd "$(dirname "$0")/../.."
mkdir -p results/m3/t1
STAGE=$1
OUT=results/m3/t1/t1_reconfig_${STAGE}.txt
if [ "$STAGE" = embed ]; then ALL="minilm bge"; else ALL="tiny roberta"; fi
ACTIVE=$(kubectl -n qa get svc $STAGE -o jsonpath='{.spec.selector.variant}')
for v in $ALL; do [ "$v" != "$ACTIVE" ] && OTHER=$v; done
now() { date +%s%3N; }
metric() { kubectl get --raw /api/v1/namespaces/qa/pods/$1:8000/proxy/metrics 2>/dev/null; }
count() { metric $1 | grep '^requests_total{' | grep 'status="ok"' | awk '{s+=$2} END {print s+0}'; }
loadsec() { metric $1 | grep '^model_load_seconds{' | awk '{print $2}'; }
ready() { kubectl -n qa get pod $1 -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' 2>/dev/null; }

measure() {
  dep=$1; t0=$2; before=" $3 "; label=$4
  pod=""; rdy=""; srv=""
  while [ $(( $(now) - t0 )) -lt 300000 ]; do
    for p in $(kubectl -n qa get pods -l app=$dep -o jsonpath='{.items[*].metadata.name}'); do
      case "$before" in *" $p "*) ;; *) pod=$p ;; esac
    done
    if [ -n "$pod" ]; then
      if [ -z "$rdy" ] && [ "$(ready $pod)" = True ]; then rdy=$(( $(now) - t0 )); fi
      if [ "$(count $pod)" != 0 ]; then srv=$(( $(now) - t0 )); break; fi
    fi
    sleep 1
  done
  echo "$label ready_ms=${rdy:-na} first_request_ms=${srv:-na} model_load_s=$(loadsec $pod)" | tee -a $OUT
}

echo "$STAGE active=$ACTIVE other=$OTHER" | tee $OUT
bash scripts/load_demo.sh 1.0 360 > results/m3/t1/t1_reconfig_${STAGE}_load.txt &
sleep 30
dep=$STAGE-$ACTIVE
before=$(kubectl -n qa get pods -l app=$dep -o jsonpath='{.items[*].metadata.name}')
t0=$(now)
kubectl -n qa scale deploy/$dep --replicas=2 > /dev/null
measure $dep $t0 "$before" "(a) one more replica of $dep"
kubectl -n qa scale deploy/$dep --replicas=1 > /dev/null
sleep 30
t0=$(now)
bash k8s/switch.sh $STAGE $OTHER > results/m3/t1/t1_reconfig_${STAGE}_switch.txt 2>&1 &
measure $STAGE-$OTHER $t0 "" "(b) first replica of $STAGE-$OTHER"
wait
cat results/m3/t1/t1_reconfig_${STAGE}_load.txt
