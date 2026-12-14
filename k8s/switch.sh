#!/bin/bash
# usage switch.sh embed|qa VARIANT
set -e
cd "$(dirname "$0")"
stage=$1
new=$2
old=$(kubectl -n qa get svc $stage -o jsonpath='{.spec.selector.variant}')
if [ "$old" = "$new" ]; then echo "$new is already active"; exit 0; fi
replicas=$(kubectl -n qa get deploy $stage-$old -o jsonpath='{.spec.replicas}')
cores=$(kubectl -n qa get deploy $stage-$old -o jsonpath='{.spec.template.spec.containers[0].resources.limits.cpu}')
echo "$(date +%T) scaling up $stage-$new to $replicas replicas with $cores cores"
bash configure.sh $stage-$new $replicas $cores
echo "$(date +%T) ready, redirecting $stage to $new"
kubectl -n qa patch svc $stage -p "{\"spec\":{\"selector\":{\"variant\":\"$new\"}}}"
sleep ${DRAIN_S:-20}
kubectl -n qa scale deploy/$stage-$old --replicas=0
echo "$(date +%T) $stage-$old scaled down"
