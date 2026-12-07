# build: docker build -f services/agentops/Dockerfile -t idea/agentops:dev .   (context = repo root)
FROM python:3.12.8-slim AS build
WORKDIR /build
COPY services/agentops/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
COPY common /build/common
RUN pip install --no-cache-dir --prefix=/install /build/common

FROM python:3.12.8-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# patch OS packages (Trivy CRITICAL gate)
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /install /usr/local
WORKDIR /app
COPY services/agentops/src ./src
COPY rubrics ./rubrics
COPY prompts ./prompts
RUN mkdir -p /data/traces /app/eval/results && chown -R 10001 /data /app/eval
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
