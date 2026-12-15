# The Horus voice service for a small cloud host. See DEPLOY.md beside this file.
# Build from the backend folder:
#   docker build -f src/horus_voice/Dockerfile -t horus-voice .
# Run with host networking, so that WebRTC media (UDP) reaches the container directly:
#   docker run -d --name horus-voice --network host --restart unless-stopped --env-file voice.env horus-voice
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HORUS_VOICE_HOST=0.0.0.0 \
    HORUS_VOICE_PORT=8765 \
    HORUS_VOICE_HOME=/tmp/horus-voice

# libgomp1 for the voice activity and turn models (onnxruntime); nothing else is needed at run time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# The same versions the backend is tested with. No opencv: the service sends no video frames.
RUN pip install "pipecat-ai[anthropic]==1.18.0" "aiortc>=1.17,<2" "starlette>=1.0,<2" "uvicorn>=0.30" "httpx>=0.27" "python-dotenv>=1.0"

WORKDIR /app
COPY src/horus_voice /app/horus_voice

RUN useradd --create-home --uid 10001 horus
USER horus

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=3).status == 200 else 1)"
CMD ["python", "-m", "horus_voice", "serve"]
