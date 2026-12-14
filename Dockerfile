FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY leadfinder ./leadfinder

RUN useradd -m appuser && mkdir -p /app/data && chown appuser:appuser /app/data

USER appuser

ENV DB_PATH=/app/data/leads.sqlite3 PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn","leadfinder.app:app","--host","0.0.0.0","--port","8000","--workers","1"]