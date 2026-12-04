# Журнал сборок

Одна запись на каждую точку сборки ([development.md](development.md#9-сборка-точки-интеграции)).

## Шаблон

```
### <дата, время> — сборка №N
Коммит: <hash> (dev)
make check: да/нет
docker compose up: да/нет
Демо в интерфейсе (загрузка set_A → анализ → карточка → решение → экспорт): да/нет
eval set_A: P=…, R=…, F1=…; set_B: P=…, R=…, F1=…
Баги: <что> → <кому>
```

## Записи

### 05.12, ночь — шаг 0 (скелет)
Коммит: см. историю `dev`.
make check: да — бэк 19 тестов + 2 xfail (скелет на заглушках), фронт 3 теста.
docker compose up: не проверено (Docker не был запущен).
Демо: конвейер на заглушках отдаёт 15 находок `set_A`; страницы фронта черновые.
eval: заглушка, метрик нет.

### 05.12 — архив контрактов парсера (`first-run-examples.zip`)
Источник: ветка `origin/parsing/txt-first-run` (b779404), файл `backend/tests/parsing/fixtures/first-run-examples.zip`. Версии формата в архиве нет; состав — README, `september.txt`, `october.txt`, `parser-output.json`, `findings-response.json`.

Совместимо с dev: оба TXT (UTF-8, LF, шапка с `created_for_testing: true`). Они скопированы без изменений в `backend/tests/e2e/fixtures/first_run/` и используются в `tests/e2e/test_parser_archive.py`. Сами JSON из архива в сборку не берём.

Расхождения `parser-output.json` с `ParsedDocument`/`Claim` (контракт 1.0):

| Архив | dev | Последствие |
|---|---|---|
| `id: "doc-september"`, `claim-september`, `finding-001` | `DOC-001`, `CLM-0001`, `FND-0001` | id в архиве — не по контракту |
| `filename`, `revision_date`, `type: "internal_regulation"` | `file_name`, `version_date`, `doc_type: "regulation"` | другие имена полей и значение enum |
| `fragments[]`: `line_start`, `line_end`, `text` (строка целиком) | `Span`: `start`, `end` (смещения в `source_text`), `line`, `quote` = срез | нет смещений — цитату нельзя проверить как срез |
| `object {text, code}`, `parameter_text`, `action` | `entity`/`entity_key`, `attribute`/`attribute_key`, `action` | другие поля, нет канонических ключей |
| `value {kind: "duration", operator: "max_interval", amount, unit: "month"}` | `Constraint {kind: exact\|range, low, high, unit, base_*, periodic, raw}` + `dimension` | нет `ValueKind` `duration`; интервал «не реже раза в N» — `periodic: true`, верхняя граница |
| `scope {aircraft_model, raw, fragment_id}` | `Scope {aircraft: [...], raw: [...]}` | одно значение вместо списка |
| `evidence_fragment_ids` (контекст + значение) | один `span`; контекст — в `supporting_spans` находки | нет `kind`, `extraction_method`, `extraction_confidence`, `modality` |

Расхождения `findings-response.json` с `Finding`:

| Архив | dev |
|---|---|
| `verdict: "CONFLICT"`, нет `subtype` | `verdict: "conflict"` + обязательный `subtype` |
| `sources[]` с `requirement`/`context`/`date_evidence` | `claim_a`, `claim_b`, `supporting_spans` |
| `proposal.rule_id: "newer_document_date"`, правка 12 → 24 мес. | такого правила нет; `newer_version` только при `newer_wins_same_level: true` |
| `decision {status: "pending", allowed_actions}` | `decision: Decision \| null` |

Главное расхождение — по правилу, а не по формату: архив выбирает более позднюю редакцию между двумя **разными** документами одного уровня. Раздел 6 ТЗ требует для разных документов иерархию или явную связь, иначе — «требуется решение эксперта». Поэтому интеграционный тест ждёт `conflict`, `type: dates`, `requires_expert: true`; дата РТО-02 может идти только подсказкой.

Адаптер на границе не нужен: парсер в `parsing/txt-first-run` уже отдаёт `ParsedDocument.model_validate(...)` и `Claim` по контракту dev, а формат архива — только пример.
