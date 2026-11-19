FROM python:3.12.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system companyos \
    && useradd --system --gid companyos --home-dir /app --shell /usr/sbin/nologin companyos \
    && mkdir -p /var/lib/companyos/documents \
    && chown -R companyos:companyos /app /var/lib/companyos

COPY --chown=companyos:companyos . .
USER companyos
EXPOSE 8000
