# Use the official OCRFlux Docker image as base
FROM chatdoc/ocrflux:latest

# Set environment variables
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Set work directory
WORKDIR /app

# Install additional system dependencies for FastAPI and model downloading
RUN apt-get update && apt-get install -y \
    curl \
    git \
    git-lfs \
    && rm -rf /var/lib/apt/lists/*

# Initialize git-lfs
RUN git lfs install

# Copy requirements for FastAPI wrapper
COPY requirements.txt .

# Install FastAPI and additional Python dependencies
# OCRFlux dependencies should already be installed in the base image
RUN pip install --no-cache-dir -r requirements.txt

# Copy FastAPI application code
COPY app/ ./app/

# Create necessary directories
RUN mkdir -p /tmp/ocrflux && \
    mkdir -p /app/logs && \
    mkdir -p /OCRFlux-3B

# Expose port for FastAPI (default 8000, configurable via PORT env var)
EXPOSE ${PORT:-8000}

# Health check for FastAPI service
HEALTHCHECK --interval=30s --timeout=30s --start-period=300s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health || exit 1

# Override the base image's entrypoint and run the FastAPI application
ENTRYPOINT []
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"] 