# Dockerfile for Render deployment
# Multi-stage build for smaller image

FROM python:3.12-slim as builder

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY pip-platform/apps/api/requirements.txt ./requirements-api.txt
COPY protocol_extractor_v2/requirements.txt ./requirements-frontend.txt

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements-api.txt && \
    pip install --no-cache-dir -r requirements-frontend.txt

# Final stage
FROM python:3.12-slim

WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    tesseract-ocr \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application code
COPY . .

# Create non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Expose ports
EXPOSE 8000 8501

# pip_api must be importable for the default uvicorn CMD (review §2.3)
ENV PYTHONPATH=/app/pip-platform/apps/api PYTHONUNBUFFERED=1

# Default command (overridden by render.yaml)
CMD ["python", "-m", "uvicorn", "pip_api.main:app", "--host", "0.0.0.0", "--port", "8000"]