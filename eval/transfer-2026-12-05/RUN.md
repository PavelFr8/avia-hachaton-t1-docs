# Сверка исторического сравнения

Исходный прогон был выполнен на 6 PDF версиями `7e96fdf` и `d9c51c2`. В [runtime.json](runtime.json) записаны ревизии и версия OCR. Для воспроизведения сравнения поместите сохранённые локальные ответы этих версий `before.json` и `after.json` в отдельную папку `WORK`. Полные ответы содержат текст архивных документов.

```sh
BENCH=eval/transfer-2026-12-05
SOURCE=corpus/real/transfer-2026-12-05
backend/.venv/bin/python "$BENCH/blind.py" "$WORK" --assignment "$BENCH/assignment.json" \
  --gold "$SOURCE/gold.json" --results "$WORK"
backend/.venv/bin/python "$BENCH/collect.py" "$WORK" "$SOURCE/gold.json" \
  --review "$BENCH/review-a.json" "$BENCH/review-b.json" \
  --novelty "$SOURCE/novelty-a.json" "$SOURCE/novelty-b.json" \
  --output "$WORK/comparison.json"
cmp "$BENCH/comparison.json" "$WORK/comparison.json"
```

При необходимости командой `eval/replay_holdout.py "$SOURCE/gold.json" "$INPUT_DIR" --verify-only --output /tmp/transfer-sources.json` можно через Python из окружения бэкенда проверить контрольные суммы оригиналов локально. Утилита `replay.py` служит для проверки окружения по историческим ревизиям.

## Повторить слепую рецензию или поиск повторов

Для новой рецензии возьмите пустой рабочий каталог. До передачи сохранённых результатов рецензентам выполните `backend/.venv/bin/python "$BENCH/blind.py" "$WORK"` и сохраните опубликованный SHA из `blind-commitment.txt`. Затем повторите команду `blind.py` с `--gold` и `--results`, опустив `--assignment`. Рецензенты получают только `review/U.json`, `review/V.json`, зафиксированный ключ и PDF. Каждый проверяет физическую страницу, исходный фрагмент, смысл полей и применимость условия по [протоколу](protocol.md). Сохраните обе рецензии до раскрытия версий, затем укажите их в `--review`.

Для отдельной проверки наложения на предыдущие семь документов укажите путь к их полному локальному экспорту в `OLD_DETAIL`. Из него используются тексты страниц. Категории в `novelty-a.json` и `novelty-b.json` также учитывают ручное сравнение с оригиналами.

```sh
backend/.venv/bin/python "$BENCH/overlap.py" "$SOURCE/gold.json" \
  corpus/real/holdout-2026-12-05/gold.json "$OLD_DETAIL" \
  --output "$WORK/overlap-candidates.json"
```
