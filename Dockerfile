FROM node:22-slim AS claude
RUN npm install --global --prefix /claude --fetch-retries=5 @anthropic-ai/claude-code@2.1.352

FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgomp1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=claude /claude /claude
ENV PATH=/claude/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/models INSIGHTS_DATA_DIR=/data INSIGHTS_BIND=0.0.0.0 DISABLE_AUTOUPDATER=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Fetched now, so the first visitor does not wait for a 500 MB download.
RUN python -c "from faster_whisper import download_model; download_model('small')"
COPY . .
RUN useradd --create-home --uid 10001 app && install -d -o app -g app -m 700 /data
USER app
ENV HF_HUB_OFFLINE=1
CMD ["python", "server.py"]
