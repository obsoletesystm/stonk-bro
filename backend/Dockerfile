FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    postgresql-client \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# The image tag, so /health reports what is running. Pass --build-arg APP_VERSION=<tag>
ARG APP_VERSION=dev
ENV VERSION=$APP_VERSION

# Create non-root user
RUN useradd -m -u 1000 stonkuser && \
    chown -R stonkuser:stonkuser /app && \
    mkdir -p /app/ml/artifacts && \
    chown -R stonkuser:stonkuser /app/ml/artifacts

USER stonkuser

# Expose port
EXPOSE 8000

# Default command (can be overridden in docker-compose)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
