FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential software-properties-common curl wget git unzip nano vim \
    python3 python3-pip python3-venv python3-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /

COPY requirements-text.txt .

# Install Jupyter and dependencies
RUN pip install --upgrade pip && \
    pip install -r requirements-text.txt && \
    pip install jupyter

COPY README.md .
COPY notebooks/load_models.ipynb .
COPY notebooks/load_dataset.ipynb .
COPY notebooks/qa_pipeline.ipynb .

# Expose Jupyter port
EXPOSE 8888

# Default command: start Jupyter Notebook
CMD ["jupyter", "notebook", "--ip=0.0.0.0", "--port=8888", "--no-browser", "--allow-root"]
