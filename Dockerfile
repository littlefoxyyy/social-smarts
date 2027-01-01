# Google's own installer, which checks the program's checksum. It always installs the latest version.
FROM python:3.13-slim AS antigravity
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates
RUN curl -fsSL https://antigravity.google/cli/install.sh -o /install.sh && bash /install.sh --dir /antigravity

FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgomp1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=antigravity /antigravity/agy /usr/local/bin/agy
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/models INSIGHTS_DATA_DIR=/data INSIGHTS_BIND=0.0.0.0 \
    INSIGHTS_ANTIGRAVITY_DIR=/accounts
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Fetched now, so the first visitor does not wait for a 500 MB download.
RUN python -c "from faster_whisper import download_model; download_model('small')"
COPY . .
RUN useradd --create-home --uid 10001 app && install -d -o app -g app -m 700 /data /accounts
USER app
ENV HF_HUB_OFFLINE=1
CMD ["python", "server.py"]
