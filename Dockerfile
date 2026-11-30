FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OEE_CORRECTIONS_DB=/var/lib/oee/supervisor_corrections.db

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --system oee \
    && useradd --system --gid oee --no-create-home oee \
    && install -d -o oee -g oee /var/lib/oee

COPY ai_module/ ai_module/
COPY backend/ backend/
COPY data_processing/ data_processing/
COPY dataset/teams/ dataset/teams/
COPY frontend/ frontend/

RUN chmod -R a+rX /app

USER oee
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
