FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install backend Python dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/backend/requirements.txt

# Copy backend source and dataset directories
COPY backend /app/backend
COPY data /app/data

# Ensure runtime-writable directories for /admin uploads and RAG plots
RUN mkdir -p /app/data/processed/rag_plots /app/data/raw/polygons \
    && chmod -R 777 /app/data /app/backend/app/rag/knowledge

WORKDIR /app/backend

EXPOSE 7860

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
