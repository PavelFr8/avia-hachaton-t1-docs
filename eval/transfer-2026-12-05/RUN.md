# Как повторить парную проверку

Выполняйте команды из корня репозитория в терминале с Git, uv, Python 3.12 и Tesseract. История Git должна содержать коммиты `7e96fdf` и `d9c51c2`. В исходном прогоне использовались Python 3.12.11, Tesseract 5.5.5 и модели `rus`, `eng`, `osd`. Ревизии, контрольные суммы моделей и число утверждений в каждом PDF приведены в [runtime.json](runtime.json).

## Подготовить окружение и восстановить шесть PDF

```sh
uv sync --project backend --frozen
BENCH=eval/transfer-2026-12-05
SOURCE=corpus/real/transfer-2026-12-05
WORK=$(mktemp -d)
TESSERACT=$(command -v tesseract)
"$TESSERACT" --list-langs
TESSDATA_PREFIX=$( "$TESSERACT" --list-langs 2>&1 | sed -n 's/^List of available languages in "\([^"]*\)".*/\1/p' )
export TESSDATA_PREFIX
for lang in rus eng osd; do test -r "$TESSDATA_PREFIX/$lang.traineddata" || exit 1; done

backend/.venv/bin/python - "$SOURCE/gold.json" "$WORK/inputs" <<'PY'
import json
from pathlib import Path
import sys
sys.path.insert(0, "eval")
from replay_holdout import load_inputs
load_inputs(json.loads(Path(sys.argv[1]).read_bytes()), Path(sys.argv[2]), download=True)
PY
```

Если дистрибутив выводит каталог моделей в другом формате, присвойте `TESSDATA_PREFIX` путь из вывода `--list-langs`. На Debian/Ubuntu языковые данные доступны в пакетах `tesseract-ocr-rus`, `tesseract-ocr-eng` и `tesseract-ocr-osd`. Загрузчик переиспользует файлы с совпадающим SHA-256. Если издатель изменил документ по исходному URL, поместите проверенную копию под именем из `gold.json` в `$WORK/inputs` и повторите шаг.

## Запустить обе версии и пересчитать опубликованные оценки

```sh
backend/.venv/bin/python "$BENCH/replay.py" "$WORK" \
  --tesseract "$TESSERACT" --tessdata "$TESSDATA_PREFIX" \
  --gold "$SOURCE/gold.json" --inputs "$WORK/inputs" \
  --frozen-sha 599cee9743915326105e5f914807d539aedaed3b9b9c65a1c8dc2052cc493a28 \
  --output "$WORK"

backend/.venv/bin/python "$BENCH/blind.py" "$WORK" --assignment "$BENCH/assignment.json" \
  --gold "$SOURCE/gold.json" --results "$WORK"
backend/.venv/bin/python "$BENCH/collect.py" "$WORK" "$SOURCE/gold.json" \
  --review "$BENCH/review-a.json" "$BENCH/review-b.json" \
  --novelty "$SOURCE/novelty-a.json" "$SOURCE/novelty-b.json" \
  --output "$WORK/comparison.json"
cmp "$BENCH/comparison.json" "$WORK/comparison.json"
```

`replay.py` загружает одинаковые байты через API каждой версии, запускает анализ и получает обе формы JSON-экспорта. Полные результаты находятся в `$WORK/before.json` и `$WORK/after.json`. Файл `$WORK/environment.json` содержит реальные пути импортов, SHA-256 бэкендов и сведения об OCR. При другом OCR возможны отличия в тексте и идентификаторах утверждений. Перед использованием прежних рецензий сверьте хеши моделей, печатные страницы и цитаты.

## Повторить слепую рецензию или поиск повторов

Для новой рецензии возьмите пустой рабочий каталог. Перед запуском версий выполните `backend/.venv/bin/python "$BENCH/blind.py" "$WORK"` и сохраните опубликованный SHA из `blind-commitment.txt`. После прогона повторите команду `blind.py` с `--gold` и `--results`, опустив `--assignment`. Рецензенты получают только `review/U.json`, `review/V.json`, зафиксированный ключ и PDF. Каждый проверяет физическую страницу, исходный фрагмент, смысл полей и применимость условия по [протоколу](protocol.md). Сохраните обе рецензии до раскрытия версий, затем укажите их в `--review`.

Для отдельной проверки наложения на предыдущие семь документов укажите путь к их полному локальному экспорту в `OLD_DETAIL`. Из него используются тексты страниц. Категории в `novelty-a.json` и `novelty-b.json` также учитывают ручное сравнение с оригиналами.

```sh
backend/.venv/bin/python "$BENCH/overlap.py" "$SOURCE/gold.json" \
  corpus/real/holdout-2026-12-05/gold.json "$OLD_DETAIL" \
  --output "$WORK/overlap-candidates.json"
```
