FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY src ./src
COPY scripts ./scripts
COPY data/terminology.json ./data/terminology.json
COPY data/corpus ./data/corpus
COPY data/eval ./data/eval
RUN python -m src.indexing.build          # bake the (synthetic) index into the image
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')" || exit 1
# one worker per replica: scale out with Azure Container Apps replicas (HTTP concurrency rule)
CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
