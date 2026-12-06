FROM python:3.12-slim
WORKDIR /app
COPY common /app/common
RUN pip install --no-cache-dir /app/common httpx pyyaml
COPY jobs/evaluation /app/jobs/evaluation
COPY eval /app/eval
COPY config /app/config
RUN useradd -u 10001 -m app && mkdir -p /app/eval/results && chown -R app /app/eval/results
USER app
CMD ["python", "jobs/evaluation/run_eval.py"]
