# Стенд и автодеплой

Стенд: **http://51.250.68.135/** — интерфейс; API доступно по `/api/`, Swagger наружу не публикуется.

## Как устроено

1. Пуш в `main` запускает CI (`make check`).
2. После зелёного CI запускается workflow [Deploy](../.github/workflows/deploy.yml):
   - `make eval` — метрики `set_A` и `set_B` для дашборда (`LLM_MODE=off`);
   - `rsync` кода на ВМ в `~/sbornik` (без `.git`, `.env`, `node_modules`, `.venv`);
   - [`deploy/up.sh`](../deploy/up.sh) на ВМ: `docker compose up -d --build` с [`docker-compose.prod.yml`](../docker-compose.prod.yml) и ожидание `/api/health`.
3. Вручную: Actions → Deploy → Run workflow.

На ВМ: Ubuntu 26.04, Docker 29, Compose 2.40, swap 2 ГБ. Интерфейс — nginx на порту 80, бэкенд наружу не открыт.

## Однократная настройка

Владелец репозитория добавляет секрет: Settings → Secrets and variables → Actions → New repository secret.

| Имя | Значение |
|---|---|
| `DEPLOY_SSH_KEY` | приватный SSH-ключ пользователя `clodex` на ВМ, целиком, включая строки `-----BEGIN…` и `-----END…` |

Адрес ВМ, пользователь и ключ хоста записаны в `env` workflow. Если IP ВМ сменится, поправьте `DEPLOY_HOST` и `DEPLOY_HOST_KEY` (`ssh-keyscan -t ed25519 <IP>`). Чтобы IP не менялся при перезапуске ВМ, сделайте его статическим в консоли Yandex Cloud.

## Ключ AI Studio на стенде

`.env` на ВМ создаётся один раз из `.env.example` и при деплое не перезаписывается. По умолчанию анализ и справка работают локально. Для опционального выбора стиля правки во встроенном демо:

1. Зайдите на ВМ:
   ```bash
   ssh clodex@51.250.68.135
   ```
2. Установите `LLM_MODE=online`, впишите `YANDEX_API_KEY`, `LLM_MODEL` и, для ключа МАИ, `YANDEX_BASE_URL`:
   ```bash
   nano ~/sbornik/.env
   ```
3. Перезапустите бэкенд:
   ```bash
   cd ~/sbornik && docker compose -p sbornik -f docker-compose.yml -f docker-compose.prod.yml up -d --force-recreate backend
   ```
4. Проверьте режим LLM:
   ```bash
   curl -s http://localhost/api/health
   ```

## Обслуживание

Логи бэкенда:

```bash
cd ~/sbornik && docker compose -p sbornik logs -f backend
```

Перезапуск без нового кода:

```bash
~/sbornik/deploy/up.sh
```

## Ограничения

- Бэкенд сохраняет документы, снимки прогонов и журнал решений в `/data/review.sqlite3`. База и черновики переживают пересборку контейнера при сохранении тома `data`. История старой версии, хранившаяся только в памяти, при первом обновлении будет потеряна.
- Во время показа избегайте пушей в `main`, чтобы деплой не прервал активный анализ.
- Стенд на HTTP без домена и TLS.
