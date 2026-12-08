# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Tesseract is the local OCR engine for scanned pages. Without it the OCR
# consensus agent has only the vision model to fall back on, which is slower and
# cannot return word-level geometry -- so scanned pages lose their per-region
# highlighting and degrade to a single full-page region.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        libtesseract-dev \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first: this layer is cached across code changes.
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && pip install "psycopg[binary]==3.2.3" pgvector==0.3.6 celery==5.4.0 \
                   redis==5.2.1 boto3==1.35.90 pytesseract==0.3.13

COPY pip_api ./pip_api

# Never run as root.
RUN useradd --create-home --uid 1000 pip && chown -R pip:pip /app
USER pip

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import httpx,sys; sys.exit(0 if httpx.get('http://localhost:8000/health',timeout=4).status_code==200 else 1)"

CMD ["uvicorn", "pip_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
