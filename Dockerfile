FROM python:3.12-slim

# supercronic — cron для контейнеров: видит переменные окружения и пишет логи в stdout.
# Бинарник под linux/amd64; для ARM-сервера нужен supercronic-linux-arm64 и его SHA1.
ENV SUPERCRONIC_URL=https://github.com/aptible/supercronic/releases/download/v0.2.36/supercronic-linux-amd64 \
    SUPERCRONIC_SHA1SUM=53a484404b0c559d64f78e9481a3ec22f782dc46 \
    SUPERCRONIC=supercronic-linux-amd64

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates tzdata \
 && curl -fsSLO "$SUPERCRONIC_URL" \
 && echo "${SUPERCRONIC_SHA1SUM}  ${SUPERCRONIC}" | sha1sum -c - \
 && chmod +x "$SUPERCRONIC" \
 && mv "$SUPERCRONIC" /usr/local/bin/supercronic \
 && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY billing ./billing
COPY main.py entrypoint.sh ./
RUN chmod +x entrypoint.sh

ENV TZ=Europe/Samara \
    CRON_SCHEDULE="0 9 15 * *" \
    PYTHONUNBUFFERED=1

ENTRYPOINT ["/app/entrypoint.sh"]
