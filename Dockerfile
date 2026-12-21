FROM node:24-bookworm-slim AS node
FROM python:3.12-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates libstdc++6 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home hpx
COPY --chown=hpx:hpx app.py .
COPY --chown=hpx:hpx static/ static/
RUN mkdir /app/.state && chown hpx:hpx /app/.state
USER hpx
EXPOSE 3000
CMD ["sh","-c","exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-3000} --workers 1 --no-access-log"]
