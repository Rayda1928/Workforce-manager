# Ozone Voyages — Centre de relation client: Workforce Manager service (FastAPI, port 8000) + business dashboard
# (Streamlit, port 8501). Routing policy: PPO V3 Risk-Aware only (demo/models/ppo_v3_risk_aware, SHA-256 checked).
# One image, two processes: see docker-compose.yml. Same pinned packages as demo/.venv (demo/requirements.txt).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src:/app/demo \
    DEMO_ARCHIVE_DIR=/data/historique

WORKDIR /app

COPY demo/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt

# code and frozen inputs are owned by root and read-only for the service user
COPY . /app
RUN useradd --create-home --uid 10001 ozone \
    # the only writable place: archive of finished days for the client history (volume in docker-compose.yml)
    && mkdir -p /data/historique && chown -R ozone /data \
    # the build fails if the PPO V3 checkpoint is missing or does not match the SHA-256 of model_card.json
    && python -c "from api import model_v3 as V3; print('PPO V3 checkpoint OK:', V3.checkpoint())"

USER ozone
WORKDIR /app/demo
EXPOSE 8000 8501

LABEL org.opencontainers.image.title="ozone-voyages-wfm" \
      org.opencontainers.image.description="CallVerse Workforce Manager RL - Ozone Voyages demo, PPO V3 Risk-Aware" \
      ppo.model="ppo_v3_risk_aware/step_2700000.zip" \
      ppo.sha256="36b4659c84a996d9d6f46117843ff23a87bb3c7e59785644e4fc2c67fdd56fe5"

# default process: the service (the dashboard overrides the command, see docker-compose.yml)
CMD ["python", "-m", "uvicorn", "product.server:app", "--app-dir", "/app/demo", "--host", "0.0.0.0", "--port", "8000"]
