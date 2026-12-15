.RECIPEPREFIX = >
MODES = optimizer static_bge static_minilm
KUBECONFIG ?= $(HOME)/.kube/config
export KUBECONFIG

.PHONY: m3 image experiments extra figures

m3: image experiments figures

image:
> sudo docker build -t qa-loadgen -f loadgen/Dockerfile.loadgen .
> sudo docker save qa-loadgen:latest | sudo k3s ctr images import -

experiments:
> for m in $(MODES); do python3 loadgen/t4.py $$m; sleep 60; done

extra:
> for m in $(MODES); do PEAK=14 python3 loadgen/t4.py $$m; sleep 60; done

figures:
> python3 loadgen/plots.py

bursty:
> for m in $(MODES); do TRACE=bursty python3 loadgen/t4.py $$m; sleep 60; done
