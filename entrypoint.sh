#!/bin/sh
set -eu

# Без аргументов — запуск по расписанию. С аргументами — разовый запуск, например:
#   docker exec -it utility-billing python main.py --backfill 2026
if [ "$#" -gt 0 ]; then
  exec "$@"
fi

echo "${CRON_SCHEDULE} cd /app && python main.py" > /app/crontab
echo "Расписание: ${CRON_SCHEDULE} (TZ=${TZ})"
exec supercronic /app/crontab
