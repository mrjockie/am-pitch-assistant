# One image for both the API and the worker. Ubuntu LTS base (Python 3.12) for a long-supported,
# on-premise friendly image.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

# LibreOffice renders PPTX slides to images (and, from Phase 3, exports decks to PDF).
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv libreoffice-impress \
      fonts-dejavu fonts-liberation curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# Optional corporate root CA(s) for a TLS-inspecting proxy: see deploy/ca/README.md.
COPY deploy/ca/ /usr/local/share/ca-certificates/corp/
RUN update-ca-certificates
ENV PIP_CERT=/etc/ssl/certs/ca-certificates.crt SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ /app/backend/
COPY prompts/ /app/prompts/
COPY seed/ /app/seed/

ENV PROMPTS_DIR=/app/prompts STORAGE_DIR=/data/storage HOME=/home/app
RUN useradd --create-home app && mkdir -p /data/storage && chown -R app /data /app
USER app

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli bootstrap && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
