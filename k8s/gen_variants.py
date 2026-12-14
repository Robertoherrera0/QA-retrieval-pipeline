variants = [
    ("embed", "minilm", "qa-embed:latest", {"EMBEDDER": "all-MiniLM-L6-v2", "CHUNK_SIZE": "128"}, 1),
    ("embed", "bge", "qa-embed:latest", {"EMBEDDER": "bge-small-en-v1.5", "CHUNK_SIZE": "128"}, 0),
    ("qa", "tiny", "qa-qa:latest", {"QA_MODEL": "tinyroberta-squad2"}, 1),
    ("qa", "roberta", "qa-qa:latest", {"QA_MODEL": "roberta-base-squad2"}, 0),
]
active = {"embed": "minilm", "qa": "tiny"}

deployment = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: {name}
  namespace: qa
spec:
  replicas: {replicas}
  selector:
    matchLabels:
      app: {name}
  template:
    metadata:
      labels:
        app: {name}
        stage: {stage}
        variant: {variant}
    spec:
      terminationGracePeriodSeconds: 10
      containers:
        - name: {stage}
          image: {image}
          imagePullPolicy: Never
          ports:
            - name: grpc
              containerPort: 50051
            - name: metrics
              containerPort: 8000
          envFrom:
            - configMapRef:
                name: qa-config
          env:
{env}
          resources:
            requests:
              cpu: "1"
              memory: 2Gi
            limits:
              cpu: "1"
              memory: 6Gi
          readinessProbe:
            tcpSocket:
              port: 8000
            initialDelaySeconds: 10
            periodSeconds: 5
            failureThreshold: 120
"""

service = """apiVersion: v1
kind: Service
metadata:
  name: {stage}
  namespace: qa
  labels:
    app: {stage}
spec:
  clusterIP: None
  selector:
    stage: {stage}
    variant: {variant}
  ports:
    - name: grpc
      port: 50051
    - name: metrics
      port: 8000
"""

docs = []
for stage, variant, image, env, replicas in variants:
    env = {**env, "BATCH_SIZE": "1", "BATCH_TIMEOUT_MS": "10", "NUM_THREADS": "1"}
    lines = "\n".join(f'            - name: {k}\n              value: "{v}"' for k, v in env.items())
    docs.append(deployment.format(name=f"{stage}-{variant}", replicas=replicas, stage=stage,
                                  variant=variant, image=image, env=lines))
for stage, variant in active.items():
    docs.append(service.format(stage=stage, variant=variant))
open("variants.yaml", "w").write("---\n".join(docs))
