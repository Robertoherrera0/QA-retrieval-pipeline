.RECIPEPREFIX = >
MODES = optimizer static_bge static_minilm
KUBECONFIG ?= $(HOME)/.kube/config
export KUBECONFIG

.PHONY: m3 image dashboard experiments b1 b2 extra figures

m3: image dashboard experiments figures

image:
> sudo docker build -t qa-loadgen -f loadgen/Dockerfile.loadgen .
> sudo docker save qa-loadgen:latest | sudo k3s ctr images import -

dashboard:
> kubectl -n monitoring create configmap qa-dashboard-m3 --from-file=k8s/dashboard-m3.json --dry-run=client -o yaml | kubectl apply -f -
> kubectl -n monitoring label configmap qa-dashboard-m3 grafana_dashboard=1 --overwrite

experiments:
> for m in $(MODES); do python3 loadgen/t4.py $$m; sleep 60; done

b1:
> for m in $(MODES); do TRACE=bursty python3 loadgen/t4.py $$m; sleep 60; done

b2:
> TRACE=drift python3 loadgen/t4.py optimizer

extra:
> for m in $(MODES); do PEAK=14 python3 loadgen/t4.py $$m; sleep 60; done

figures:
> python3 loadgen/plots.py