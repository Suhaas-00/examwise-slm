# T2 Campus Intranet Production Container (D-1=T2)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 elig

COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY spec ./spec
COPY config ./config
COPY web ./web
COPY scripts ./scripts
COPY cli.py ui.py ./

RUN mkdir -p /app/data /app/models/gguf /app/reports \
    && chown -R elig:elig /app

USER elig

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "elig.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
