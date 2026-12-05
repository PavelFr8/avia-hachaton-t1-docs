# Голден-сет, дашборд результатов и чат-бот помощи — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Демо-набор из двух документов, дашборд результатов с разбором по типу и чат-бот в «Помощи».

**Architecture:** PR 1 (`front/demo-dashboard-help`) — данные и фронт без смены API: демо-файлы встраиваются во фронт, сводка считается на клиенте из `listFindings`, состояние экрана живёт в URL `/findings`. PR 2 (`api/help-chat`, от PR 1) — пятая LLM-задача `help_answer`, `HelpService` с запасным поиском по темам, два эндпоинта и чат на фронте.

**Tech Stack:** FastAPI, Pydantic v2, rapidfuzz, PyYAML, pytest; React 19, TypeScript, react-query, react-router, recharts ^3.11.3 (уже в `package.json`), vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-05-demo-dashboard-help-design.md`

## Global Constraints

- Python: Black 79, flake8, двойные кавычки, Google import order. Команды: `make check` (= lint + test + check-api), бэкенд-тесты `cd backend && uv run pytest`, фронт `cd frontend && npm test`.
- TDD: сначала падающий тест, потом код. Существующие тесты не удалять и не ослаблять.
- Коммиты: `feat:`/`fix:`/`test:`/`docs:`/`refactor:`, коротко, без `Co-Authored-By`. Не пушить в `main` и `dev`.
- Новых зависимостей нет: `recharts`, `rapidfuzz`, `pyyaml` уже стоят.
- LLM — только через `LLMGateway`. В LLM не уходит текст документов. Вердикты, правила и числа от LLM не зависят.
- Исходные файлы документов не изменяются.
- Тесты проходят без сети с `LLM_MODE=off`.
- Тексты интерфейса дословно: «Попробовать на примере», «Разобрать все», «Требует решения», «Не вставляйте в чат текст документов», «Я отвечаю только на вопросы о работе со „Сборщиком правок“», «Не нашёл ответа, посмотрите темы ниже».
- Чат: вопрос 1–500 символов, история до 6 реплик, ответ модели до 1200 символов.
- Известно: в `main` падают 3 теста `test_counted_operations` и Black на `tests/parsing/test_plain_requirements.py` (зона Пашка). Их не трогаем; «зелёный» здесь значит «падают только они».

## Review Focus

1. Проверка без находок → сводка показывает «Расхождений не найдено» и ссылку «К документам», без пустых графиков. Тест — Task 4.
2. Находки только одного типа → одна карточка типа, графики не рисуют пустые категории. Тест — Task 3.
3. `type=` с типом, которого нет в проверке → список пишет «По выбранным условиям находок нет» и даёт ссылку «К сводке». Тест — Task 5.
4. Повторное нажатие «Попробовать на примере», когда в системе уже есть другие документы → анализ запускается ровно на только что загруженных `doc_ids`. Тест — Task 2.
5. Ответ модели с неизвестными `topic_ids` или пустой → неизвестные темы отброшены, пустой ответ уходит в FAQ; сетевая ошибка на фронте → сообщение об ошибке, вопрос остаётся в поле. Тесты — Task 8 и Task 9.

---

## Часть 1. PR 1 — голден-сет и дашборд

### Task 1: Голден-сет `corpus/synthetic/demo/`

**Files:**
- Create: `corpus/synthetic/demo/demo1_normativ.txt`, `corpus/synthetic/demo/demo2_reglament.txt`, `corpus/synthetic/demo/gold.json`, `corpus/synthetic/demo/README.md`
- Create: `backend/tests/e2e/test_demo_set.py`
- Modify: `backend/tests/conftest.py` (константы `DEMO_DIR`, `DEMO_FILES`)

**Interfaces:**
- Produces: `DEMO_DIR = REPO_DIR / "corpus" / "synthetic" / "demo"`, `DEMO_FILES = sorted(DEMO_DIR.glob("demo*.txt"))`; файлы `demo1_normativ.txt`, `demo2_reglament.txt` (фронт в Task 2 берёт их по маске `demo*.txt`).

- [ ] **Step 1: Write `gold.json`** — 8 записей D01–D08 в формате `set_A/gold.json` (`scenario`, `verdict`, `subtype`, `type`, `severity`, `claims[{file, clause}]`, для D01 ещё `rule: "hierarchy"` и `winner`). Вердикты и типы — по таблице 5.1 спецификации: D01 conflict/numeric, D02 conflict/units, D03 compatible/units (`equal_after_conversion`), D04 conflict/dates, D05 conflict/modality, D06 conflict/terminology, D07 compatible/numeric (`disjoint_scope`), D08 insufficient_data/dates (`incomparable_basis`).
- [ ] **Step 2: Write the failing test** `test_demo_set.py`, повторяя `test_set_a.py`:
  - `test_demo_matches_gold`: каждый сценарий найден по ключу `{file, clause}`, вердикт совпадает, `len(findings) == 8`, у D03 и D07 вердикт не `conflict`;
  - `test_demo_quotes_are_slices`: каждая цитата == `source_text[start:end]`;
  - `test_demo_sources_unchanged`: sha256 обоих файлов до и после анализа равны.
- [ ] **Step 3: Run** `cd backend && uv run pytest tests/e2e/test_demo_set.py -q` → FAIL (нет файлов).
- [ ] **Step 4: Write the two TXT.** Шапка как в `set_A`: `created_for_testing: true`, Обозначение, Наименование, Тип документа (норматив / регламент), Редакция, Дата редакции, Источник. Объекты и коды — новые (например, «стойка шасси СШ-4», «цилиндр уборки ЦУ-9»), не из `set_A`/`set_B`. В регламенте есть ссылка на норматив. Формулировки брать из распознаваемых шаблонов `set_A`.
- [ ] **Step 5: Run the test.** Если сценарий не найден или дал другой вердикт — менять формулировку в TXT, не код анализа. Повторять до PASS.
- [ ] **Step 6: Write `README.md`** набора: назначение (демо, не слепой комплект), таблица D01–D08, команда запуска теста.
- [ ] **Step 7: Commit** — `test: add demo golden set with gold answers`.

### Task 2: Кнопка «Попробовать на примере»

**Files:**
- Create: `frontend/src/demo/demoSet.ts`, `frontend/src/demo/demoSet.test.ts`
- Modify: `frontend/src/pages/DocumentsPage.tsx`, `frontend/src/pages/DocumentsPage.test.tsx`, `frontend/src/pages/FindingsPage.tsx` (пустое состояние без проверок), `frontend/Dockerfile`

**Interfaces:**
- Consumes: файлы Task 1; `api.uploadDocuments(files: File[]): Promise<Document[]>`, `api.startAnalysis(body: AnalysisRequest): Promise<AnalysisRun>`.
- Produces: `demoFiles(): File[]` (2 файла, `type: 'text/plain'`, имена как в корпусе); `runDemo(llmMode: AnalysisRequest['llm_mode']): Promise<AnalysisRun>` — загружает `demoFiles()` и запускает анализ с `doc_ids` ровно этих документов.

- [ ] **Step 1: Write failing tests:**
  - `demoSet.test.ts`: `demoFiles()` возвращает 2 файла с именами `demo1_normativ.txt`, `demo2_reglament.txt` и непустым текстом; `runDemo('off')` вызывает `startAnalysis` с `{ llm_mode: 'off', doc_ids: [ids из ответа uploadDocuments] }` (Review Focus 4);
  - `DocumentsPage.test.tsx`: есть кнопка «Попробовать на примере»; после клика и `status: 'done'` страница уходит на `/findings?run=<id>`.
- [ ] **Step 2: Run** `cd frontend && npx vitest run src/demo src/pages/DocumentsPage.test.tsx` → FAIL.
- [ ] **Step 3: Implement.** `import.meta.glob('../../../corpus/synthetic/demo/demo*.txt', { query: '?raw', import: 'default', eager: true })`, как в `api/mocks.ts`. В `DocumentsPage` кнопка рядом с загрузкой: мутация `runDemo(health.data?.llm_mode ?? 'off')`, `onSuccess` → `setRunId(run.run_id)` (переход уже делает существующий `useEffect`). В режиме моков кнопку не показывать. В пустом состоянии `FindingsPage` (проверок ещё нет) рядом с «Загрузить документы» — ссылка «Попробовать на примере» на `/documents`. В `frontend/Dockerfile` после строки с `set_A`: `COPY corpus/synthetic/demo/ /app/corpus/synthetic/demo/`.
- [ ] **Step 4: Run** те же тесты → PASS; `npm run typecheck`.
- [ ] **Step 5: Commit** — `feat: add one-click demo set on the upload page`.

### Task 3: Сводка по проверке (чистые функции)

**Files:**
- Create: `frontend/src/findings/summary.ts`, `frontend/src/findings/summary.test.ts`

**Interfaces:**
- Produces:
  ```ts
  type Count = { key: string; label: string; total: number; open: number }
  type PairCount = { a: string; b: string; total: number }   // имена файлов, a < b
  type RunSummary = {
    total: number; open: number; decided: number
    conflicts: number; highConflicts: number; compatible: number
    byType: Count[]       // только типы с total > 0, порядок TYPE_LABELS
    byVerdict: Count[]    // только непустые, порядок VERDICT_LABELS
    bySeverity: Count[]   // high, medium, low — только непустые
    pairs: PairCount[]    // по убыванию total
  }
  function summarize(findings: Finding[], documents: Record<string, Document>): RunSummary
  function scopeFindings(findings: Finding[], params: URLSearchParams): Finding[]  // type, verdict, severity, status, q
  ```

- [ ] **Step 1: Write failing tests** на моковых находках (`api/mocks`): числа `total/open/decided/conflicts/highConflicts/compatible`; `byType` без пустых типов и с одним типом даёт один элемент (Review Focus 2); `pairs` считает пару независимо от порядка `claim_a/claim_b`; `scopeFindings` с `type=units` оставляет только units, с `status=open` — только без решения, `q` ищет по объекту, цитатам и имени файла.
- [ ] **Step 2: Run** `npx vitest run src/findings` → FAIL.
- [ ] **Step 3: Implement.** Логику фильтров и поиска перенести из `FindingsPage.tsx` (строки с `facets`, `visible`) в `scopeFindings`, без изменения поведения.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** — `feat: summarize findings by type, verdict, severity and document pair`.

### Task 4: Дашборд — ключевой экран (контрольная точка)

**Files:**
- Create: `frontend/src/components/RunDashboard.tsx`, `frontend/src/styles/dashboard.css`
- Modify: `frontend/src/pages/FindingsPage.tsx`, `frontend/src/pages/FindingsPage.test.tsx`

**Interfaces:**
- Consumes: `summarize`, `RunSummary` (Task 3).
- Produces: `RunDashboard({ summary, typeUrl, reviewUrl }: { summary: RunSummary; typeUrl: (type: string) => string; reviewUrl: (type?: string) => string })`. В `FindingsPage` вид выбирается так: есть `finding` → студия; есть `type` или `view=all` → список; иначе → сводка.

- [ ] **Step 1: Write failing tests** в `FindingsPage.test.tsx`:
  - сводка показывает плитки «Всего находок», «Требуют решения», «Противоречия», «Не противоречие» с числами из моков;
  - карточка типа «Единицы измерения» ведёт на `?run=…&type=units`; «Разобрать» в карточке — на первую открытую находку этого типа с `type=units`;
  - кнопка «Разобрать все» ведёт на первую открытую находку;
  - проверка без находок → «Расхождений не найдено» и ссылка «К документам» (Review Focus 1).
- [ ] **Step 2: Run** `npx vitest run src/pages/FindingsPage.test.tsx` → FAIL.
- [ ] **Step 3: Implement** по 5.2 спецификации: шапка с экспортом и «Разобрать все · N открытых»; плитки; `recharts` — `BarChart` по типам (полосы «открыто/решено»), `PieChart` по вердиктам (кольцо), `BarChart` по критичности, каждый в `ResponsiveContainer` с `aria-label` и подписями значений; матрица пар — `<table>` с заливкой ячейки по `total`; карточки типов с кнопками «Разобрать» и «Список». Цвета — токены из `styles/tokens.css`. Раскладка 375 px: плитки 2×2, графики и карточки в одну колонку.
- [ ] **Step 4: Run** → PASS; `npm run lint && npm run typecheck`.
- [ ] **Step 5: Screenshots.** `docker compose up --build` (или `make run`), загрузить пример, снять `/findings?run=…` на 1440 и 375 px.
- [ ] **Step 6: Commit** — `feat: show run dashboard with charts and type cards`.
- [ ] **Step 7: CHECKPOINT — показать скриншоты Максиму и ждать одобрения.** Пока ждём, можно делать Task 7–8 (бэкенд чат-бота).

### Task 5: Список и студия по фильтру, фикс бейджа

**Files:**
- Modify: `frontend/src/pages/FindingsPage.tsx`, `frontend/src/components/FindingList.tsx`, `frontend/src/styles/review-studio.css`, `frontend/src/pages/FindingsPage.test.tsx`

**Interfaces:**
- Consumes: `scopeFindings` (Task 3), правила вида (Task 4).

- [ ] **Step 1: Write failing tests:**
  - на `?type=units&finding=<id>` очередь студии содержит только находки units, счётчик «Находка 1 из 2», «Следующее» ведёт на следующую units;
  - на `?type=terminology`, если таких нет → «По выбранным условиям находок нет» и ссылка «К сводке» (Review Focus 3);
  - в списке есть ссылка «К сводке», бейдж «Требует решения» на месте.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Студия использует `scopeFindings(list, params)` для очереди, счётчика и пагинации. Ссылки внутри студии сохраняют `type` и фильтры. В CSS: `.rv-badge { white-space: nowrap }`, у колонки «Решение» `min-width` под бейдж; на узком экране строки — карточки.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** — `fix: scope review queue to the chosen type and keep decision badge on one line`.

### Task 6: Проверка и PR 1

- [ ] `make check` → падают только 3 известных теста Пашка и Black на его файле.
- [ ] `docker compose up --build` → сценарий в браузере: «Попробовать на примере» → сводка → карточка типа → разбор → принять → сводка обновилась. Скриншоты 375 и 1440.
- [ ] Обновить `docs/integration-log.md` (запись о сборке) и `README.md` (раздел про голден-сет).
- [ ] `git push -u origin front/demo-dashboard-help`, PR в `main`. В описании — что сделано, как проверено, оговорка про красный CI из-за тестов Пашка.

---

## Часть 2. PR 2 — чат-бот (ветка `api/help-chat` от PR 1)

### Task 7: Контракт `help_answer`

**Files:**
- Modify: `backend/src/sbornik/domain/enums.py`, `backend/src/sbornik/domain/models.py`, `docs/contract.md`, `backend/src/sbornik/adapters/llm/gateway.py`
- Create: `backend/tests/contract/test_help_models.py`

**Interfaces:**
- Produces:
  ```python
  class LlmTask(StrEnum): ...; HELP_ANSWER = "help_answer"
  class HelpSource(StrEnum): LLM = "llm"; FAQ = "faq"; NONE = "none"
  class HelpTopic(BaseModel): topic_id: str; question: str; answer: str
  class HelpTurn(BaseModel): role: Literal["user", "assistant"]; text: str
  class HelpQuestion(BaseModel):
      question: str = Field(min_length=1, max_length=500)
      history: list[HelpTurn] = Field(default_factory=list, max_length=6)
  class HelpAnswer(BaseModel): answer: str; source: HelpSource; topic_ids: list[str]
  ```

- [ ] **Step 1: Write failing test** `test_help_models.py`: `LlmTask("help_answer")`; `HelpQuestion(question="")` и вопрос длиной 501 → `ValidationError`; история из 7 реплик → `ValidationError`; `HelpAnswer` сериализуется с `source == "faq"`.
- [ ] **Step 2: Run** `uv run pytest tests/contract/test_help_models.py -q` → FAIL.
- [ ] **Step 3: Implement** модели и enum. В `contract.md`: строка `LlmTask` (пять задач), раздел моделей, две строки HTTP API (`GET /api/help/topics` → `list[HelpTopic]`, 200; `POST /api/help/ask` → `HelpAnswer`, 200, 422). В `gateway.py` — ветка `elif task == LlmTask.HELP_ANSWER:` с инструкцией: отвечай по-русски, коротко, только по `topics` из payload; укажи `topic_ids` использованных тем; на вопрос не о продукте верни фразу из Global Constraints.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** — `feat: add help_answer LLM task and help models to the contract`.

### Task 8: `HelpService` и эндпоинты

**Files:**
- Create: `backend/src/sbornik/application/help.py`, `backend/src/sbornik/application/help_topics.yaml`, `backend/src/sbornik/api/routers/help.py`, `backend/tests/api/test_help.py`
- Modify: `backend/src/sbornik/api/container.py`, `backend/src/sbornik/api/main.py`, `frontend/openapi.json`, `frontend/src/api/schema.d.ts` (через `make gen-api`)

**Interfaces:**
- Consumes: модели Task 7; `build_gateway(mode, telemetry) -> YandexGateway | None`.
- Produces:
  ```python
  def load_help_topics(path: Path) -> list[HelpTopic]
  class HelpLlmOutput(BaseModel): answer: str; topic_ids: list[str]
  class HelpService:
      def __init__(self, topics: list[HelpTopic], gateway: LLMGateway | None) -> None
      def topics(self) -> list[HelpTopic]
      def ask(self, question: HelpQuestion) -> HelpAnswer
  ```
  `Container.help: HelpService`, шлюз — `build_gateway(settings.llm_mode, telemetry)`. Роутер `prefix="/help"`: `GET /topics`, `POST /ask`.

- [ ] **Step 1: Write failing tests** `test_help.py`:
  - `GET /api/help/topics` → 200, не меньше 12 тем, у каждой непустые `topic_id`, `question`, `answer`;
  - через API при `LLM_MODE=off`: «Как скачать отчёт?» → `source == "faq"` и тема про экспорт в `topic_ids`; «Какая завтра погода?» → `source == "none"`, ответ «Не нашёл ответа, посмотрите темы ниже»; пустой вопрос → 422;
  - `HelpService` с фейковым шлюзом: ответ модели принят (`source == "llm"`); неизвестные `topic_ids` отброшены; пустой ответ или ответ длиннее 1200 символов → FAQ; шлюз вернул `None` → FAQ (Review Focus 5);
  - фейковый шлюз получает payload с ключами `question`, `history`, `topics` и без текста документов.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_help.py -q` → FAIL.
- [ ] **Step 3: Implement.** `help_topics.yaml` — 12–15 тем по 5.3 спецификации (тексты — по фактическому поведению: форматы TXT/DOCX/PDF/XLSX, вердикты из `VERDICT_LABELS`, R1–R6, экспорт JSON/HTML/DOCX, черновик в `DATA_DIR/drafts`, режимы LLM, голден-сет). Запасной поиск: `rapidfuzz.process.extractOne` по `question + answer` тем, порог подобрать так, чтобы тесты выше проходили.
- [ ] **Step 4: Run** → PASS; `make gen-api`; `make check-api` чистый после коммита.
- [ ] **Step 5: Commit** — `feat: answer product questions with LLM and topic search fallback`.

### Task 9: Чат в «Помощи»

**Files:**
- Create: `frontend/src/pages/HelpPage.tsx`, `frontend/src/pages/HelpPage.test.tsx`, `frontend/src/help/search.ts`, `frontend/src/styles/help.css`
- Modify: `frontend/src/pages/StudioPages.tsx` (убрать `HelpPage`), `frontend/src/App.tsx` (импорт), `frontend/src/api/client.ts`, `frontend/src/api/types.ts`, `frontend/src/api/mocks.ts`

**Interfaces:**
- Consumes: `HelpTopic`, `HelpQuestion`, `HelpAnswer` из `schema.d.ts` (Task 8).
- Produces: `api.listHelpTopics(): Promise<HelpTopic[]>`, `api.askHelp(body: HelpQuestion): Promise<HelpAnswer>`; в моках `askHelp` отвечает через `searchTopics(question, topics): HelpAnswer` из `help/search.ts`.

- [ ] **Step 1: Write failing tests** `HelpPage.test.tsx`: отправка вопроса показывает реплику пользователя и ответ с меткой «из справки» (`source: 'faq'`) или «ответ модели» (`'llm'`); клик по подсказке отправляет её текст; `askHelp` отклонён → `role="alert"` и текст остаётся в поле (Review Focus 5); темы из `listHelpTopics` выводятся списком; есть предупреждение «Не вставляйте в чат текст документов».
- [ ] **Step 2: Run** `npx vitest run src/pages/HelpPage.test.tsx` → FAIL.
- [ ] **Step 3: Implement.** История — последние 6 реплик в `history`. Поле ввода — `maxLength={500}`. Кнопка «Отправить» заблокирована, пока ждём ответа. Над темами — 4 подсказки-вопроса из первых тем.
- [ ] **Step 4: Run** → PASS; `npm run lint && npm run typecheck`; скриншоты 375 и 1440.
- [ ] **Step 5: Commit** — `feat: add help chat with suggested questions`.

### Task 10: Проверка и PR 2

- [ ] `make check` → падают только известные тесты Пашка.
- [ ] Docker: при `LLM_MODE=off` бот отвечает из FAQ; при ключе в `.env` — ответ модели, вызов виден в телеметрии.
- [ ] `git push -u origin api/help-chat`, PR в `main` (база — PR 1). В описании — правка контракта, просьба об «ок» Сани и Пашка, правка `gateway.py` в зоне Пашка.

### Task 11: Новые фичи

- [ ] Показать Максиму список из 5.4 спецификации с рекомендацией («Принять все по правилу» внутри типа). По выбору — отдельный дизайн и план.
