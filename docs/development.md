# Порядок разработки и сборки

Это соглашение команды: как три человека и их агенты пишут код параллельно и собирают его в одно приложение. Общие правила работы агента — в [AGENTS.md](../AGENTS.md), поля и API — в [contract.md](contract.md), устройство анализа — в [architecture.md](architecture.md).

## 1. Зоны и владельцы

Каждая папка принадлежит одному человеку. Агент правит только папки своей зоны. Если нужна правка в чужой зоне — пиши задачу владельцу или делай PR с его согласия.

| Зона | Владелец | Папки | Что отдаёт другим |
|---|---|---|---|
| **Парсинг** | Саня | `backend/src/sbornik/adapters/parsers/`, `backend/src/sbornik/domain/extraction/`, `backend/lexicons/` (кроме `glossary_manual.yaml`), `backend/tests/parsing/` | `parse_document`, `extract_claims`, `load_lexicons`; ключевые слова типов в `config/hierarchy.yaml` |
| **Анализ и LLM** | Пашок | `backend/src/sbornik/domain/analysis/`, `backend/src/sbornik/adapters/llm/`, `backend/src/sbornik/adapters/candidates/`, `backend/config/` (кроме ключевых слов типов), `backend/tests/analysis/`, `backend/tests/llm/`, `eval/` | `analyze`, `explain`, `LLMGateway`, `eval/results/latest.json` |
| **Бэкенд, интерфейс, данные** | Максим | `backend/src/sbornik/api/`, `backend/src/sbornik/application/`, `backend/src/sbornik/settings.py`, `backend/src/sbornik/samples.py`, `backend/src/sbornik/adapters/storage/`, `backend/src/sbornik/adapters/exporters/`, `backend/src/sbornik/adapters/telemetry/`, `backend/tests/api/`, `backend/tests/e2e/`, `frontend/`, `exporter/`, `corpus/`, `backend/lexicons/glossary_manual.yaml`, `docker-compose.yml`, `.github/`, `Makefile` | API, `run_analysis`, хранение, экспорт, сервис выгрузки архива, телеметрия, фронт с дашбордом, комплекты `set_A` и `set_B` |
| **Контракт** (общее) | все трое | `backend/src/sbornik/domain/models.py`, `enums.py`, `ports.py`, `docs/contract.md`, `contracts/`, `backend/tests/contract/` | — |

Структура репозитория:

```
backend/
  pyproject.toml, uv.lock
  config/                 hierarchy.yaml, rules.yaml, severity.yaml, llm.yaml
  lexicons/               units, modality, conditions, parameters, aircraft, glossary_manual
  src/sbornik/
    api/                  FastAPI: роутеры, зависимости, main.py
    application/          run_analysis, decide, export, cascade, metrics
    domain/
      models.py enums.py ports.py
      extraction/         дерево пунктов, распознаватели, утверждения
      analysis/           пары, условия, проверки, R1–R6, критичность, уверенность, explain
    adapters/
      parsers/            txt, docx, pdf, xlsx — реестр по расширению
      llm/                gateway, prompts/, cache, verifier
      candidates/         blocking, tfidf
      storage/            sqlite
      exporters/          json, html, docx
      telemetry/          sqlite + jsonl
  tests/
    contract/ parsing/ analysis/ llm/ api/ e2e/
frontend/                 React + Vite + TS
contracts/                примеры моделей (JSON)
corpus/
  real/sources.csv        реальные открытые документы
  synthetic/set_A/        5 TXT + gold.json
  synthetic/set_B/        слепой комплект + gold.json
eval/                     metrics.py, results/latest.json
docs/
```

## 2. Ветки и слияние

- **`main`** — документация и сдаваемые версии. Код в `main` попадает только из `dev` на точках сборки.
- **`dev`** — интеграционная ветка с кодом. Она всегда зелёная: `make check` проходит.
- **Ветка задачи** — от свежего `dev`, имя `<зона>/<коротко>`: `parsing/txt-reader`, `analysis/numeric-rule`, `api/findings`, `front/finding-card`.

Как вливать в `dev`:
1. `git fetch && git rebase origin/dev`.
2. `make check` зелёный локально.
3. PR в `dev`. В описании: что сделано, какие сценарии S… закрыты, как проверено.
4. Вливает владелец зоны. PR с изменением контракта вливается только после «ок» двух других.

Правила:
- одна задача — одна зона, PR до ~400 строк;
- `dev` и `main` не переписываем (`push --force` запрещён);
- **агент сам не вливает в `dev` и `main` и не пушит в них** — это делает человек.

## 3. Контракт сначала

**Шаг 0 — скелет — сделан** (ветка `dev`). Что в нём есть:
- `backend/`: `pyproject.toml` + `uv.lock`, модели, перечисления и порты строго по [contract.md](contract.md), весь HTTP API, хранение и телеметрия в памяти, экспорт JSON, сбор метрик для админки;
- **заглушки** всех публичных функций чужих зон. Они отдают данные из `contracts/*.json`, поэтому конвейер работает целиком: загрузка `set_A` → анализ → 15 находок → решения → экспорт → метрики;
- `frontend/`: Vite + React + TS, типы из OpenAPI, клиент API, режим моков, три черновые страницы (документы, находки, админка). Дизайна пока нет;
- `Makefile`, CI (`.github/workflows/ci.yml`), `docker-compose.yml`, `.env.example`.

Каждая заглушка помечена в docstring словом **ЗАГЛУШКА**:

| Файл | Чья | Что делает сейчас |
|---|---|---|
| `adapters/parsers/__init__.py` → `parse_document` | Саня | читает TXT в UTF-8; метаданные берёт из `documents.sample.json` по имени файла; блоков и пунктов нет |
| `domain/extraction/__init__.py` → `extract_claims` | Саня | отдаёт утверждения из `claims.sample.json` для файлов `set_A` |
| `domain/analysis/__init__.py` → `analyze`, `explain` | Пашок | отдаёт находки из `findings.sample.json`, если оба утверждения есть во входе |
| `adapters/llm/gateway.py` → `YandexGateway` | Пашок | всегда отвечает `None` («модель недоступна») |
| `eval/metrics.py` | Пашок | пишет «не реализовано» и выходит с кодом 1 |

Владелец **заменяет свою заглушку реализацией, не меняя сигнатуру**. Сборка не ломается, а тесты на `set_A` сразу показывают, где реализация расходится с эталоном.

Тест-скелет (обязательный тест 1) помечен `xfail(strict=True)`: на заглушках он падает. Когда парсер и анализ заработают, он пройдёт, `strict` превратит это в ошибку — тогда снимите маркер. Пропускать или ослаблять тест нельзя.

**Как менять контракт:**
- **Добавить необязательное поле с умолчанием** — PR меняет `contract.md`, модель, пример в `contracts/` и контрактный тест; нужен «ок» одного соседа.
- **Переименовать, удалить, сменить тип или сигнатуру** — то же плюс правка всех потребителей в этом же PR; нужен «ок» обоих соседей.
- Нельзя: менять контракт молча, держать «временную» копию модели в своей зоне, добавлять поля в JSON мимо модели.

## 4. Как писать код

**Сначала тест.** Тест пишется до кода и падает по ожидаемой причине. Для бага тест воспроизводит ошибку. Тесты лежат в `backend/tests/<зона>/`.

**Бэкенд:**
- Python 3.12, менеджер `uv`, Pydantic v2;
- стиль из `food-control`, как в AGENTS.md: Black (79), flake8 с `import-order-style = google` и двойными кавычками;
- типы у всех публичных функций;
- `logging` вместо `print`;
- без `TODO` в коде — открытые вопросы пишем в PR;
- доменный код (`domain/`) чистый: без сети, файлов, глобального состояния и текущего времени;
- все обращения к LLM — только через `LLMGateway`. Прямых вызовов `openai`/`httpx` к модели вне `adapters/llm/` нет;
- регулярные выражения и словари — в `lexicons/*.yaml` с id правила; у каждого правила есть примеры «фраза → разбор» в тестах.

**Фронтенд:**
- TypeScript `strict`, функциональные компоненты;
- серверное состояние — `@tanstack/react-query`;
- типы API — только сгенерированные (`src/api/schema.d.ts`, алиасы в `src/api/types.ts`); все запросы — через `src/api/client.ts`;
- цвета — только CSS-переменные из `src/styles/tokens.css` (палитра T1, коралловый только для `conflict`);
- UI-киты не ставим без согласования. Порядок дизайна — по AGENTS.md: сначала ключевой экран (карточка находки), одобрение, потом остальные.

**Команды** (из корня репозитория):

```bash
make install        # uv sync + npm ci
make check          # всё, что проверяет CI: линт, typecheck, тесты, актуальность типов API
make run            # бэк на :8000 и фронт на :5173
make mocks          # только фронт на моках из contracts/, без бэка
make gen-api        # поменяли API → перегенерировать openapi.json и типы фронта
make eval           # eval на set_A и set_B → eval/results/latest.json
```

```bash
cd backend && uv sync && uv run black --check . && uv run flake8 && uv run pytest
```

```bash
cd frontend && npm ci && npm run lint && npm run typecheck && npm test
```

## 5. Зависимости

Список ниже уже согласован — ставить можно без вопросов. Всё остальное согласуется, как сказано в AGENTS.md.

| Где | Пакеты |
|---|---|
| бэкенд | `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `python-multipart`, `httpx`, `openai`, `pyyaml`, `charset-normalizer`, `python-docx`, `pdfplumber`, `openpyxl`, `razdel`, `pymorphy3`, `pymorphy3-dicts-ru`, `pint`, `rapidfuzz`, `scikit-learn`, `jinja2` |
| бэкенд, разработка | `pytest`, `black`, `flake8`, `Flake8-pyproject`, `flake8-import-order`, `flake8-quotes` |
| фронтенд | `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `recharts` |
| фронтенд, разработка | `vite`, `@vitejs/plugin-react`, `typescript` 5.9 (`openapi-typescript` пока не работает с TS 7), `openapi-typescript`, `oxlint`, `vitest`, `@testing-library/react`, `@testing-library/dom`, `jsdom` |

**Не ставим в MVP:** torch и всё, что его тянет; локальные модели; Docling, GLiNER, BGE-M3, Z3, vLLM, LangChain, LlamaIndex и аналоги; PyMuPDF (лицензия AGPL); векторные БД.

## 6. Обязательные тесты

Их нельзя удалять, пропускать (`skip`) или ослаблять. Если тест мешает — обсуждаем, а не отключаем.

| # | Тест | Где | Владелец |
|---|---|---|---|
| 1 | **Скелет.** Два TXT: «Длина образца К должна составлять ровно 5 мм» и «…ровно 7 мм», оба регламенты одного уровня → одна находка `conflict`, обе цитаты, пункты, `requires_expert`. Заменить «7 мм» на «0,5 см» → `compatible/equal_after_conversion`, конфликта нет | `tests/e2e` | Максим |
| 2 | **Цитаты:** у каждой находки на `set_A` каждая цитата равна `source_text[start:end]` | `tests/e2e` | Максим |
| 3 | **`set_A` против `gold.json`:** все 15 записей найдены; S08c и S15 не дают находок; S03, S09, S10 — не `conflict` | `tests/e2e` | Пашок |
| 4 | **R3 раньше иерархии** (S10) | `tests/analysis` | Пашок |
| 5 | **`unresolved_scope`** срабатывает, только если условие есть хотя бы у одной стороны | `tests/analysis` | Пашок |
| 6 | **Неизменность вердиктов:** `analyze` с фейковым шлюзом и без LLM дают одинаковые `verdict`, `rule`, `winner_doc_id` | `tests/llm` | Пашок |
| 7 | **Верификатор** отклоняет ответ LLM с числом или цитатой не из пакета | `tests/llm` | Пашок |
| 8 | **Ловушки парсинга:** «ГОСТ Р 1234-2020» и «RRJ-95» — не диапазон и не минус; «01.03.2026» — не дробь; «12 мес.» не рвёт предложение; «ч» — час или часть; «п. 4.2» в тексте — ссылка, а не новый пункт | `tests/parsing` | Саня |
| 9 | **Контракт:** `contracts/*.json` валидны моделями; OpenAPI собирается в типы фронта | `tests/contract` | Максим |
| 10 | **Исходники не меняются:** sha256 файлов до и после анализа, экспорта и черновика одинаковы | `tests/e2e` | Максим |
| 11 | **Без сети:** весь набор тестов проходит с `LLM_MODE=off`; сеть в тестах не используется | все | все |

## 7. LLM, данные, секреты

- Ключи только в `.env`, в git — `.env.example` без значений. Ключ в коде, логах, тестах или скриншотах — блокер PR.
- В LLM уходят только открытые и синтетические тексты. Текст документа идёт в поле JSON как недоверенные данные, не в системный промпт.
- Промпты лежат в `adapters/llm/prompts/<задача>_v<N>.md`. Меняешь промпт — повышаешь версию.
- Кэш ответов — `.cache/llm/`, в git не кладём. Перед защитой прогреваем кэш на демо-машине прогоном по `set_A` и `set_B`.
- Исходные файлы документов не изменяются никогда. Черновик редакции пишется в копии в `data/drafts/`.
- Каждый реальный документ — строка в `corpus/real/sources.csv`: номер, название, URL, дата получения, sha256.

## 8. Когда задача готова

- тест написан первым и проходит; `make check` зелёный;
- контракт не менялся или менялся по разделу 3;
- поведение, команды или формат изменились → обновлены README и `docs/`;
- в PR указаны сценарии S… и как проверено;
- нет `print`, `TODO`, закомментированного кода и секретов.

## 9. Сборка: точки интеграции

| Когда | Что должно работать |
|---|---|
| **Сб 13:00 — сборка №1** | через API: загрузка 5 TXT `set_A` → анализ → находки. Реальные парсер и анализ хотя бы на S01, S03, S09. Фронт показывает список и карточку на реальных данных |
| **Сб 20:00 — сборка №2 = MVP** | все сценарии `set_A` проходят (тест 3); фильтры, решения, журнал, экспорт JSON/HTML; прогон `set_B` и разбор промахов |
| **Вс, за 3 ч до защиты — фриз** | только исправления багов. `dev` → `main`, тег `defense` |

**Как собираемся** (на каждой точке):
1. За 30 минут до точки каждый вливает готовое в `dev`. Что не готово — остаётся в своей ветке, в `dev` остаётся заглушка.
2. Максим на **чистом клоне** `dev`:
   - `make check`;
   - `docker compose up`;
   - в интерфейсе: загрузить `set_A` → анализ → карточка → решение → экспорт;
   - `make eval`.
3. Результат — запись в `docs/integration-log.md`: коммит, что прошло, метрики, найденные баги и кому они.
4. Баги чинит владелец зоны в своей ветке и вливает в `dev`. Повторяем шаг 2.
5. На фризе: PR `dev` → `main`, тег `defense`. Повторяем шаг 2 на `main`, прогреваем кэш LLM, записываем видео-бэкап демо.

## 10. Как поставить задачу агенту

Шаблон — копируй и заполняй:

```
Прочитай AGENTS.md, docs/development.md, docs/contract.md.
Зона: <парсинг | анализ и LLM | бэкенд и интерфейс>. Ветка: <зона>/<тема> от origin/dev.
Сценарии: S…, S… (docs/test-scenarios.md, corpus/synthetic/set_A).
Вход: …  Выход: функция … из docs/contract.md §4 (сигнатуру не менять).
Сначала тест: … — должен упасть по причине …
Готово, когда: тест проходит, make check зелёный, заглушка … заменена.
Не трогать: папки других зон и контракт. Нужна правка контракта — остановись и опиши её.
В конце: что изменил, как проверил, какие допущения.
```

Если задачу делят несколько агентов, у каждого свои модуль, вход, выход и общий тест на стыке, как требует AGENTS.md.
