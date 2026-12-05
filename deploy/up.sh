#!/usr/bin/env bash
# Пересобирает и перезапускает стенд на ВМ, затем ждёт /api/health
# бэкенда и /api/exports/health сервиса выгрузки.
# Запуск из папки с кодом на ВМ: ./deploy/up.sh
set -euo pipefail

cd "$(dirname "$0")/.."

# .env создаётся один раз из примера; ключ AI Studio вписывают руками
if [ ! -f .env ]; then
    cp .env.example .env
    chmod 600 .env
fi

compose=(docker compose -p sbornik
    -f docker-compose.yml -f docker-compose.prod.yml)

"${compose[@]}" up -d --build --remove-orphans

for attempt in $(seq 1 60); do
    if curl -fsS http://localhost/api/health &&
        curl -fsS http://localhost/api/exports/health; then
        echo
        docker image prune -f > /dev/null
        exit 0
    fi
    sleep 2
done

echo "Стенд не ответил на health-проверки за 2 минуты" >&2
"${compose[@]}" ps
"${compose[@]}" logs --tail 50 backend exporter
exit 1
