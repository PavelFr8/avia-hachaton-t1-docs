# Контракт: данные, функции модулей, API

Версия контракта **1.0** (`CONTRACT_VERSION` в `backend/src/sbornik/domain/models.py`). Код моделей — `domain/models.py`, перечислений — `domain/enums.py`, интерфейсов — `domain/ports.py`. Это уже реализовано в ветке `dev`, и при расхождении текста с кодом правьте оба в одном PR.

Этот файл — **источник правды** для всех, кто пишет код: людей и агентов. Если код, архитектура или моки расходятся с этим файлом, главнее он. Порядок изменения контракта описан в [development.md](development.md#3-контракт-сначала).

Живые примеры всех моделей лежат в [`contracts/`](../contracts). Они сгенерированы из комплекта [`set_A`](../corpus/synthetic/set_A), поэтому смещения цитат в них настоящие:

| Файл | Что внутри | Кто использует до готовности соседей |
|---|---|---|
| `documents.sample.json` | 5 документов `set_A` с метаданными | фронт, анализ |
| `claims.sample.json` | 32 утверждения по всем сценариям | анализ (Пашок) — вместо парсера |
| `findings.sample.json` | 15 находок S01–S14 со всеми вердиктами | фронт, экспорт (Максим) — вместо анализа |
| `admin-metrics.sample.json` | дашборд метрик (значения выдуманы) | фронт админки |

Контрактный тест `backend/tests/contract/test_samples.py` валидирует все четыре файла моделями Pydantic. Если поменял модель — обнови пример и тест в том же PR.

## 1. Идентификаторы и форматы

| Что | Формат | Пример |
|---|---|---|
| документ | `DOC-` + 3 цифры, по порядку загрузки | `DOC-001` |
| утверждение | `CLM-` + 4 цифры | `CLM-0042` |
| находка | `FND-` + 4 цифры | `FND-0007` |
| запуск анализа | `RUN-` + 4 цифры | `RUN-0001` |
| решение эксперта | `DEC-` + 4 цифры | `DEC-0001` |
| дата | ISO `YYYY-MM-DD` | `2026-03-01` |
| дата и время | ISO 8601 с часовым поясом | `2026-12-06T10:15:00+03:00` |

**Позиции цитат.** `source_text` — текст файла после декодирования; переводы строк приведены к `\n`, больше ничего не меняется. `start` и `end` — индексы символов Python в `source_text`, конец не включается. Всегда выполняется `source_text[start:end] == quote`. Нормализация для поиска (пробелы, тире, регистр) делается на копии с картой позиций, а цитата всегда берётся из `source_text`. Во фронте индексы совпадают с индексами строк JS, пока в тексте нет символов вне BMP; в документах их нет.

**Номер пункта** `clause`:
- `"4.2"`, `"4.2.а"` — пункт и подпункт;
- `"header"` — шапка документа;
- `null` — пункт не найден.

Для показа есть `clause_label`: «п. 4.2 а)», «шапка документа».

**Не измерено — `null`, не 0.** Это касается метрик, уверенности, дат и всех необязательных полей.

## 2. Перечисления

Все перечисления — `StrEnum` в `backend/src/sbornik/domain/enums.py`. В JSON это строки в нижнем регистре.

| Перечисление | Значения | Комментарий |
|---|---|---|
| `DocType` | `normative`, `standard`, `regulation`, `instruction`, `notice`, `drawing`, `other` | норматив/ФАП, ГОСТ/стандарт/СТО, регламент, инструкция, извещение, чертёж |
| `DocStatus` | `active`, `superseded`, `cancelled`, `unknown` | по шапке или по правке человека |
| `FileFormat` | `txt`, `md`, `docx`, `pdf`, `xlsx` | В Markdown распознаются нумерованные заголовки с `#`. Цитаты сохраняют исходную разметку. |
| `ClaimKind` | `quantity`, `requirement`, `definition`, `reference`, `metadata` | количество; требование к действию; определение термина; ссылка на документ; поле шапки |
| `Dimension` | `length`, `mass`, `pressure`, `temperature`, `torque`, `speed`, `ratio`, `calendar_time`, `flight_hours`, `flight_cycles`, `landings`, `count`, `date`, `none` | наработка (`flight_hours`, `flight_cycles`, `landings`) в календарное время не переводится |
| `ValueKind` | `exact`, `range`, `date`, `text` | `exact`: `low == high`; `range`: любая граница может быть `null` (= бесконечность) |
| `Force` | `must`, `must_not`, `may`, `should`, `unknown` | сила требования |
| `Polarity` | `positive`, `negative` | «допускается **не** выполнять» = `may` + `negative` |
| `Verdict` | `conflict`, `compatible`, `version`, `insufficient_data`, `anomaly` | |
| `Subtype` | см. таблицу ниже | |
| `ContradictionType` | `numeric`, `units`, `dates`, `terminology`, `reference`, `modality` | шесть типов из ТЗ, поле `type` |
| `Severity` | `high`, `medium`, `low` | |
| `RuleId` | `active_edition`, `explicit_supersede`, `special_scope`, `hierarchy`, `explicit_link`, `expert`, `newer_version` | R1…R6. Значение `newer_version` сохранено для чтения старых карточек |
| `DecisionAction` | `accept`, `reject`, `edit` | |
| `RunStatus` | `queued`, `running`, `done`, `failed` | |
| `LlmMode` | `online`, `offline`, `off` | В `online` сетевому вызову нужны ключ и модель. В `offline` шлюз фиксирует пропуск вызова, в `off` анализ работает без шлюза. |
| `LlmTask` | `extraction_assist`, `same_subject`, `definition_equivalence`, `explanation`, `help_answer` | значения протокола; сетевые задачи — выбор стиля унификации (`explanation`) и распознавание цели вопроса (`help_answer`) |
| `HelpSource` | `run`, `llm`, `faq`, `none` | Данные запуска, прежние ответы модели, локальная справка или отсутствие ответа. |
| `Stage` | `parse`, `extract`, `pair`, `check`, `resolve`, `explain`, `export` | этапы для телеметрии |
| `TraceOutcome` | `pass`, `fail`, `info` | шаг пути решения: всё в порядке / найдено расхождение / просто факт |

**Вердикт и подтип.** Подтип всегда согласован с вердиктом:

| `verdict` | `subtype` | Когда | Сценарий |
|---|---|---|---|
| `conflict` | `incompatible` | значения одновременно невыполнимы | S04, S08b, S11 |
| `conflict` | `limits_differ` | пределы разные, но пересекаются: строже одно из них | S01, S02, S12 |
| `conflict` | `modality_clash` | must × must_not, must × (may + negative) | S05 |
| `conflict` | `definition_differs` | разные определения одного термина | S06 |
| `compatible` | `equal_after_conversion` | равны после пересчёта единиц | S03 |
| `compatible` | `disjoint_scope` | условия применения не пересекаются | S09 |
| `compatible` | `special_scope` | частное требование в делегированной области (R3) | S10 |
| `compatible` | `modality_compatible` | must × may и подобные | — |
| `version` | `edition_change` | значение изменилось между редакциями одного документа | S08 |
| `version` | `outdated_reference` | ссылка на заменённую или отменённую редакцию | S07 |
| `insufficient_data` | `unresolved_scope` | условие есть, но не разобрано | — |
| `insufficient_data` | `incomparable_basis` | наработка против календаря и т. п. | S14 |
| `insufficient_data` | `external_reference` | значение задано ссылкой на документ вне комплекта | S13 |
| `insufficient_data` | `missing_metadata` | нет типа документа, даты или редакции, а от них зависит вывод | — |
| `anomaly` | `dimension_error` | в самом тексте единица не подходит параметру | — |

Совпадающие значения в одинаковых единицах находку **не создают** (S15). Утверждения из документа со статусом `superseded` в находки `conflict` не попадают (S08c).

**Как выбирается `type`:**
1. `version` → всегда `reference`.
2. Определения → `terminology`. Требования к действию → `modality`.
3. Количества:
   - `units`, если обозначения единиц разные, а размерность одна;
   - иначе `dates`, если `value.periodic` или размерность `calendar_time` или `date`;
   - иначе `numeric`.

**Критичность** берётся из `config/severity.yaml`. Для `compatible` и `edition_change` — `null`.

## 3. Модели

Pydantic v2, файл `backend/src/sbornik/domain/models.py`. Поля без значения по умолчанию обязательны.

```python
CONTRACT_VERSION = "1.0"


class Span(BaseModel):
    doc_id: str
    clause: str | None              # "4.2", "4.2.а", "header", None
    clause_label: str               # "п. 4.2 а)", "шапка документа"
    page: int | None = None         # для PDF
    line: int | None = None         # с 1
    start: int                      # индекс в source_text, включительно
    end: int                        # не включительно
    quote: str                      # == source_text[start:end]


class Document(BaseModel):
    doc_id: str
    file_name: str
    format: FileFormat
    title: str | None = None
    designation: str | None = None  # "СТО-ТО-02", "ГОСТ Р 1234-2020"
    doc_type: DocType | None = None
    priority_level: int | None = None   # 1 — высший; из config/hierarchy.yaml
    edition: str | None = None          # "2"
    version_date: date | None = None
    effective_date: date | None = None
    supersedes: list[str] = []          # ["СТО-ТО-02 ред. 1"]
    status: DocStatus = DocStatus.UNKNOWN
    source_url: str | None = None
    retrieved_at: date | None = None
    sha256: str
    created_for_testing: bool = False
    header_span: Span | None = None
    metadata_edited: bool = False       # человек правил метаданные
    warnings: list[str] = []
    ocr_pages: list[int] = []           # страницы PDF, текст которых дал OCR


class Block(BaseModel):
    block_id: str
    doc_id: str
    kind: Literal["heading", "paragraph", "list_item", "table_row",
                  "header_field"]
    start: int
    end: int
    page: int | None = None
    line: int | None = None


class Clause(BaseModel):
    clause_id: str                  # "4.2"
    doc_id: str
    label: str                      # "п. 4.2"
    parent_id: str | None = None    # "4"
    title: str | None = None        # заголовок пункта, передаёт объект вниз
    start: int
    end: int
    line: int | None = None


class ParsedDocument(BaseModel):
    document: Document
    source_text: str
    blocks: list[Block]
    clauses: list[Clause]


class Constraint(BaseModel):
    kind: ValueKind
    low: float | None = None            # в исходной единице
    high: float | None = None
    low_inclusive: bool = True
    high_inclusive: bool = True
    unit: str | None = None             # "мм", "фунт", "лётный час"
    base_low: float | None = None       # в базовой единице
    base_high: float | None = None
    base_unit: str | None = None        # "mm", "kg", "Pa", "N*m", "day", "FH"
    periodic: bool = False              # "каждые N", "не реже 1 раза в N"
    approximate: bool = False           # пересчёт приближённый: мес → сут
    date_value: date | None = None
    text: str | None = None             # определение; "согласно таблице 3 РЭ-77"
    raw: str                            # фрагмент текста, из которого взято


class Modality(BaseModel):
    force: Force
    polarity: Polarity = Polarity.POSITIVE
    explicit: bool = True               # False: "выполняется" вместо "должен"
    raw: str | None = None


class Delegation(BaseModel):
    raw: str                            # "если иное не установлено регламентом…"
    to_doc_types: list[DocType]         # кому разрешено установить иное


class Scope(BaseModel):
    aircraft: list[str] = []            # ["RRJ-95LR"]
    engine: list[str] = []
    mode: list[str] = []
    environment: list[str] = []         # ["температура наружного воздуха ниже минус 40 °C"]
    phase: list[str] = []               # ["после замены гидроаккумулятора ГА-12"]
    exception: str | None = None        # "кроме …", "за исключением …"
    delegation: Delegation | None = None
    unresolved: list[str] = []          # условия, которые не удалось разобрать
    raw: list[str] = []                 # исходные фрагменты условий


class Reference(BaseModel):
    designation: str                    # "СТО-ТО-02"
    edition: str | None = None
    date: date | None = None
    raw: str
    target_doc_id: str | None = None    # документ комплекта, если найден


class Claim(BaseModel):
    claim_id: str
    doc_id: str
    span: Span
    kind: ClaimKind
    entity: str | None = None           # "кронштейн КК-7"
    entity_key: str | None = None       # нормализованный ключ для поиска пар
    attribute: str | None = None        # "зазор в шарнирном соединении"
    attribute_key: str | None = None
    action: str | None = None           # для requirement: "проверка герметичности соединений"
    dimension: Dimension = Dimension.NONE
    value: Constraint | None = None
    modality: Modality | None = None    # только для kind=requirement
    scope: Scope = Scope()
    references: list[Reference] = []
    term: str | None = None             # для definition
    extraction_method: str              # "rule:<id>" или "llm-assist"
    extraction_confidence: float        # 1.0 / 0.85 / 0.7 — см. architecture.md §7
    warnings: list[str] = []


class TraceStep(BaseModel):
    code: Literal["same_subject", "edition", "scope", "compare", "resolve"]
    title: str
    detail: str
    outcome: TraceOutcome


class Resolution(BaseModel):
    rule: RuleId | None = None          # это rule_applied из ТЗ
    winner_doc_id: str | None = None
    winner_claim_id: str | None = None
    requires_expert: bool = False
    reason: str = ""
    hints: list[str] = []               # "РУ-05 новее", "18 мм строже 16 мм"
    missing_data: list[str] = []


class Proposal(BaseModel):
    text: str
    target_doc_id: str
    target_clause: str | None = None
    replace_from: str | None = None     # дословно из цитаты целевого пункта
    replace_to: str | None = None
    source: Literal["template", "llm"] = "template"


class Recommendation(BaseModel):
    """Подсказка эксперту при requires_expert. Вариант и текст подсказки формирует код.
    Решение не принимается без эксперта."""
    basis: Literal["stricter", "earliest_of_both"]
    claim_ids: list[str]                # stricter — один claim, earliest_of_both — оба
    text: str                           # «Рекомендуем … : при нём выполняется и второе требование»
    text_source: Literal["template", "llm"] = "template"
    proposal: Proposal | None = None    # правка, если эксперт примет рекомендацию (только stricter)


class ConfidenceParts(BaseModel):
    extraction: float
    scope: float
    check: float                        # confidence = extraction * scope * check


class DecisionIn(BaseModel):
    action: DecisionAction
    final_text: str | None = None       # обязателен при action=edit
    comment: str | None = None
    user: str = "expert"


class Decision(DecisionIn):
    decision_id: str
    run_id: str
    finding_id: str
    original_text: str | None = None    # предложение системы на момент решения
    at: datetime


class Finding(BaseModel):
    finding_id: str
    run_id: str
    verdict: Verdict
    subtype: Subtype
    type: ContradictionType
    severity: Severity | None = None
    claim_a: Claim
    claim_b: Claim
    supporting_spans: list[Span] = []   # третий документ: шапка, извещение
    decisive_condition: str
    rule_trace: list[TraceStep]
    resolution: Resolution
    confidence: float
    confidence_parts: ConfidenceParts
    proposal: Proposal | None = None    # None для compatible и при requires_expert
    explanation: str
    explanation_source: Literal["template", "llm"] = "template"
    llm_used: bool = False
    stale_edition_of: str | None = None # doc_id утратившей силу редакции с тем же значением (S08b)
    recommendation: Recommendation | None = None  # только при requires_expert
    decision: Decision | None = None    # последнее решение эксперта


class CascadeItem(BaseModel):
    span: Span                          # где осталось старое значение
    current_raw: str                    # "500 лётных часов"
    expected_raw: str                   # "400 лётных часов"
    reason: str


class AnalysisSettings(BaseModel):
    run_id: str                              # analyze проставляет его в Finding.run_id
    analysis_date: date
    llm_mode: LlmMode = LlmMode.OFF
    limits_differ_is_conflict: bool = True   # config/rules.yaml


class AnalysisRequest(BaseModel):
    doc_ids: list[str] | None = None    # None — все загруженные
    analysis_date: date | None = None   # None — сегодня (берёт API, не домен)
    llm_mode: LlmMode = LlmMode.OFF


class RunCounts(BaseModel):
    documents: int
    blocks: int
    requirement_sentences: int | None = None   # пока зоны не отдают — None
    claims: int
    claims_llm_assist: int
    candidate_pairs: int | None = None
    findings: int


class AnalysisRun(BaseModel):
    run_id: str
    status: RunStatus
    created_at: datetime
    finished_at: datetime | None = None
    analysis_date: date
    llm_mode: LlmMode
    doc_ids: list[str]
    stage: Stage | None = None          # текущий этап, пока running
    counts: RunCounts | None = None
    findings_by_verdict: dict[Verdict, int] = {}
    llm_invariance: bool | None = None  # сравнение при фактически использованном ответе LLM
    error: str | None = None
```

Модели телеметрии и метрик — в разделе 7.

### Справка (чат «Помощь»)

```python
class HelpTopic(BaseModel):
    topic_id: str
    question: str
    answer: str


class HelpTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=1200)


class HelpQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[HelpTurn] = Field(default_factory=list, max_length=6)
    run_id: str | None = None
    finding_id: str | None = None
    # вопрос из одних пробелов отклоняется валидатором (422)


class HelpAnswer(BaseModel):
    answer: str
    source: HelpSource              # run | faq | none | llm (зарезервировано)
    topic_ids: list[str]
```

Помощник отвечает по локальной справке и сохранённым данным выбранной проверки. Клиент передаёт `run_id` на странице проверки и `finding_id` в карточке. Номер, указанный в вопросе, имеет приоритет. История до шести реплик помогает связать короткое уточнение с предыдущим ответом в той же проверке. Ответ по данным проверки имеет источник `run` и пустой `topic_ids`. Ответ со ссылкой на тему справки имеет источник `faq`. При недостатке сведений источник равен `none`.

В серверном режиме `LLM_MODE=online` помощник может распознать цель свободного вопроса, для которого локальный поиск не нашёл ответа. Провайдер получает отсортированное множество кодов из закрытого словаря. Например, вопрос «Какая доля попаданий и промахов?» даёт `hit`, `miss`, `share`. В ответ принимается код сводки, качества, ожидающих решения карточек или времени обработки. Приложение сверяет код с признаками и заново запрашивает факты выбранной проверки. Текст вопроса, история, данные документов и идентификаторы остаются на сервере приложения. При недоступности модели или неподходящем коде действует обычный локальный ответ. Вызов отражается в телеметрии как `help_answer` для выбранного запуска.

## 4. Функции модулей (стыки)

Это публичные функции, через которые зоны общаются. Протоколы `LLMGateway`, `Repository`, `TelemetrySink` лежат в `domain/ports.py`, адаптеры их реализуют. В `dev` у каждой функции уже есть **заглушка** на данных из `contracts/` — владелец заменяет её реализацией, не меняя сигнатуру. Сигнатуры не меняются без процедуры из development.md. Всё остальное внутри зоны — на усмотрение владельца.

Доменные функции **чистые**: без сети, без файлов, без глобального состояния, без `datetime.now()` и `date.today()`. Дата анализа приходит аргументом.

### Парсинг — Саня

```python
# backend/src/sbornik/adapters/parsers/__init__.py
def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Читает файл по расширению (реестр парсеров), строит блоки, дерево
    пунктов и метаданные из шапки. Не бросает на кривой шапке — пишет
    warnings. Неподдерживаемый формат → UnsupportedFormatError."""

# backend/src/sbornik/domain/extraction/__init__.py
def extract_claims(
    parsed: ParsedDocument,
    lexicons: Lexicons,
    llm: LLMGateway | None,
) -> list[Claim]:
    """Локальное извлечение по правилам и словарям с точной привязкой к источнику."""

def load_lexicons(path: Path) -> Lexicons: ...
```

### Анализ и LLM — Пашок

```python
# backend/src/sbornik/domain/analysis/__init__.py
def analyze(
    documents: list[Document],
    claims: list[Claim],
    settings: AnalysisSettings,
    llm: LLMGateway | None,
    *,
    source_documents: Iterable[ParsedDocument] = (),
) -> list[Finding]:
    """Сравнивает утверждения с учётом условий и правил R1–R6.
    По разобранным источникам проверяет точный пункт в другой редакции
    и внутренние расхождения. В одном документе проверяются отдельные
    нумерованные пункты с общим родителем и явно совпадающим предметом.
    При расхождении такого рода обе цитаты передаются эксперту."""

def explain(
    findings: list[Finding],
    documents: list[Document],
    llm: LLMGateway | None,
) -> list[Finding]:
    """Для встроенного демо задача explanation выбирает один из двух стилей
    унификации. Код формирует proposal.text из исходной структурированной
    замены. Обоснование и рекомендация рассчитываются локально."""

# backend/src/sbornik/domain/ports.py; реализация — adapters/llm/gateway.py
# (YandexGateway + build_gateway(mode, telemetry) -> LLMGateway | None)
class LLMGateway(Protocol):
    def complete_json(
        self,
        task: LlmTask,
        prompt_version: str,
        payload: dict,
        schema: type[T],
    ) -> T | None:
        """При пропуске вызова, ошибке запроса или проверки схемы
        возвращает None. Шлюз регистрирует результат в TelemetrySink."""
```

Пашок также пишет `eval/metrics.py` и кладёт результат в `eval/results/latest.json` по модели `QualityReport` (раздел 7).

### Бэкенд, хранение, телеметрия — Максим

```python
# backend/src/sbornik/application/analysis.py
class AnalysisService:
    def start(self, request: AnalysisRequest) -> AnalysisRun:
        """Создаёт запуск в статусе queued; неизвестный doc_id →
        UnknownDocumentError (API отвечает 422)."""

    def execute(self, run_id: str) -> AnalysisRun:
        """extract (кэш по sha256) → analyze → explain → сохранить;
        телеметрия по этапам. Если LLM включена — второй прогон analyze
        без LLM и llm_invariance. Ошибка → status=failed, error."""

# backend/src/sbornik/application/documents.py
class DocumentService:
    def upload(self, file_name: str, content: bytes) -> Document:
        """Копия файла в DATA_DIR/uploads/<doc_id>/<имя>, затем
        parse_document. Тот же sha256 → существующий документ."""

# backend/src/sbornik/domain/ports.py
class Repository(Protocol): ...      # документы, запуски, находки, решения
class TelemetrySink(Protocol):
    def record_stage(self, record: StageRecord) -> None: ...
    def record_llm_call(self, record: LLMCallRecord) -> None: ...
```

`DocumentPatch` повторяет редактируемые поля `Document` (`title`, `designation`, `doc_type`, `priority_level`, `edition`, `version_date`, `effective_date`, `supersedes`, `status`, `source_url`, `retrieved_at`), все необязательные. `FindingFilters`: `verdict`, `type`, `severity`, `doc_id` — все необязательные.

## 5. HTTP API

Префикс `/api`. Ошибки — формат FastAPI по умолчанию: `{"detail": "..."}`. Типы фронта генерируются из `/openapi.json` командой `npm run gen:api`. Руками типы API не пишем.

| Метод и путь | Запрос | Ответ | Коды |
|---|---|---|---|
| `GET /api/health` | — | `{status, contract_version, llm_mode, llm_available: bool \| null}` | 200 |
| `POST /api/documents` | multipart, поле `files` (несколько) | `list[Document]` | 201; 415 — формат не поддерживается. Тот же sha256 → вернуть существующий документ |
| `GET /api/documents` | Необязательный `run_id` возвращает снимки документов выбранного прогона. По умолчанию возвращаются текущие загрузки. | `list[Document]` | 200, 404 |
| `GET /api/documents/{doc_id}` | — | `Document` | 200, 404 |
| `GET /api/documents/{doc_id}/text` | Необязательный `run_id` возвращает исходный текст и пункты на момент прогона, в том числе после удаления загрузки. | `{doc_id, source_text, clauses: list[Clause]}` | 200, 404 |
| `PATCH /api/documents/{doc_id}` | `DocumentPatch` | `Document`; при изменении значения устанавливается `metadata_edited=true` | 200, 404, 422 |
| `DELETE /api/documents/{doc_id}` | — | — | 204, 404 |
| `POST /api/analyses` | `AnalysisRequest` | `AnalysisRun` (status `queued`) | 202 |
| `GET /api/analyses` | — | `list[AnalysisRun]`, новые сверху | 200 |
| `GET /api/analyses/{run_id}` | — | `AnalysisRun`; фронт опрашивает раз в 1 с до `done`/`failed` | 200, 404 |
| `GET /api/analyses/{run_id}/findings` | query: `verdict`, `type`, `severity`, `doc_id` | `list[Finding]` | 200, 404 |
| `GET /api/analyses/{run_id}/findings/{finding_id}` | — | `Finding` | 200, 404 |
| `GET /api/analyses/{run_id}/groups` | — | Сводки по требованиям из снимка завершённого прогона. Для каждого пункта указаны источник, уровень, значение и предложенная замена | 200, 404, 409 |
| `POST /api/analyses/{run_id}/groups/{group_id}/accept` | — | Сводка с `accepted=true`. Одной операцией записываются решения по целевым пунктам. Повторный запрос возвращает тот же результат. При разногласии старших источников или с предыдущим решением редактора возвращается 409 | 201, 404, 409 |
| `GET /api/analyses/{run_id}/findings/{finding_id}/cascade` | — | `list[CascadeItem]` | 200, 404; пока 501 |
| `POST /api/analyses/{run_id}/findings/{finding_id}/decisions` | `DecisionIn` | `Decision` | 201, 404, 422 (edit без `final_text`) |
| `GET /api/decisions` | query: `run_id` | `list[Decision]` — журнал | 200 |
| `GET /api/analyses/{run_id}/export` | query: `format=json\|full\|html\|docx` | файл, `Content-Disposition: attachment` | 200, 404, 422 |
| `GET /api/admin/metrics` | query: `run_id` (по умолчанию последний) | `AdminMetrics` | 200, 404 (неизвестный запуск) |
| `GET /api/help/topics` | — | `list[HelpTopic]` | 200 |
| `POST /api/help/ask` | `HelpQuestion` | `HelpAnswer` | 200, 422 (пустой или из одних пробелов вопрос, вопрос длиннее 500 символов, в истории больше 6 реплик или реплика длиннее 1200 символов) |
| `POST /api/analyses/{run_id}/draft` | — | `DraftResult`: копии с принятыми правками в `data/drafts/<run_id>/` | 201, 404 |

Номер находки уникален внутри запуска, поэтому все пути к находке вложены в `/analyses/{run_id}`.

Порядок находок в списке: сначала `conflict` по критичности (`high` → `low`), затем `version`, `insufficient_data`, `anomaly`, `compatible`. Внутри группы — по `finding_id`.

## 6. Экспорт JSON (схема ТЗ)

Кнопка JSON скачивает `GET /api/analyses/{run_id}/export?format=json` в формате куратора. У результата один корневой массив `findings`. У каждой записи ровно десять строковых полей: `doc_a`, `section_a`, `doc_b`, `section_b`, `object`, `type`, `rule_applied`, `unification`, `quote_a`, `quote_b`. Документ обозначается именем загруженного файла без расширения. При совпадении имён добавляется расширение, а при полном совпадении — идентификатор. Для замечания о регистре фамилии одного источника достаточно, поэтому три поля стороны B пустые. Для совместимых требований в `unification` указано, что правка не требуется. Пустая выдача имеет вид `{"findings": []}`. Если решение опирается на дополнительные фрагменты, в `rule_applied` после правила для каждого приводятся имя файла, место в документе и дословная цитата. Поля `quote_a` и `quote_b` сохраняют цитаты двух сравниваемых утверждений.

Журнал хранится в `DATA_DIR/review.sqlite3` вместе с находками и снимками документов каждого прогона. Повторное решение по находке добавляет запись в журнал. Карточка показывает последнее сохранённое решение. Перезапуск с тем же каталогом данных сохраняет историю.

Полный результат доступен по `GET /api/analyses/{run_id}/export?format=full` и по прежнему адресу без параметров. В нём сохранены все извлечённые утверждения, включая утверждения без пары, границы и единица нормализованного значения, ссылки на документы и исходные координаты. Поле `decisions` содержит журнал данного прогона. Внутренние модели в имена ТЗ переводит экспортёр:

```json
{
  "contract_version": "1.0",
  "generated_at": "2026-12-06T10:30:00+03:00",
  "analysis_date": "2026-12-06",
  "run_id": "RUN-0001",
  "llm_invariance": true,
  "documents": [
    {"doc_id": "DOC-001", "title": "…", "doc_type": "normative",
     "version_date": "2026-01-15", "priority_level": 1,
     "source_url": null, "file_name": "doc1_normy_to.txt"}
  ],
  "claims": [
    {"claim_id": "CLM-0002", "doc_id": "DOC-001", "location": "п. 5.1, строка 20",
     "entity": "кронштейн КК-7", "attribute": "зазор в шарнирном соединении",
     "value": "не более 0,5", "unit": "мм", "modality": null,
     "quote": "Зазор в шарнирном соединении кронштейна КК-7 — не более 0,5 мм."}
  ],
  "conflicts": [
    {"conflict_id": "FND-0001", "claim_a": "CLM-0002", "claim_b": "CLM-0018",
     "verdict": "conflict", "subtype": "limits_differ",
     "type": "numeric", "severity": "high", "rule_applied": "hierarchy",
     "requires_expert": false, "proposal": "В РТО-95-04 п. 3.1 заменить …",
     "confidence": 0.9, "decisive_condition": "…", "explanation": "…",
     "rule_trace": [], "supporting_quotes": [], "decision": null}
  ]
}
```

- В `conflicts` попадают **все** находки, вердикт — в поле `verdict`.
- Полный отчёт сохраняет снимок карточки документа на дату прогона, включая `source_url`, `retrieved_at` и `sha256`. В `claims` сохраняются `term`, `action`, `dimension` и `modality_details` с полярностью и исходной формулировкой. В `conflicts` поля `resolution`, `proposal_details` и `confidence_parts` содержат основание решения и идентификаторы источников, точную замену и составляющие оценки уверенности соответственно.
- В `location` выводятся пункт и страница, например «п. 4.2, стр. 7». В текстах без деления на страницы выводится номер строки из исходника.
- `modality` — значение `force`; `may` + `negative` выгружается как `may_not`.

## 7. Телеметрия и метрики

```python
class StageRecord(BaseModel):
    run_id: str | None                  # None для разбора при загрузке
    stage: Stage
    started_at: datetime
    duration_ms: int
    items_in: int | None = None
    items_out: int | None = None


class LLMCallRecord(BaseModel):
    at: datetime
    run_id: str | None
    task: LlmTask
    model: str
    prompt_version: str                 # "explanation_v2"
    attempt: int                        # 1 или 2
    cache_hit: bool
    status: Literal["ok", "schema_error", "rejected_by_verifier",
                    "http_error", "timeout", "skipped_offline"]
    latency_ms: int | None = None       # None при cache_hit
    tokens_in: int | None = None
    tokens_out: int | None = None


class TypeQuality(BaseModel):
    type: ContradictionType | None      # None — итог по всем типам
    tp: int
    fp: int
    fn: int
    precision: float | None             # None, если tp + fp == 0
    recall: float | None
    f1: float | None


class QualityReport(BaseModel):         # eval/results/latest.json = list[QualityReport]
    dataset: Literal["set_A", "set_B", "demo"]
    evaluated_at: datetime
    commit: str | None
    per_type: list[TypeQuality]
    overall: TypeQuality
    compatible_accuracy: float | None
    version_accuracy: float | None
    citation_exactness: float | None    # доля цитат, где source[start:end] == quote
    verdict_invariance: bool | None


class StageTiming(BaseModel):
    stage: Stage
    last_ms: int | None
    p50_ms: int | None
    p95_ms: int | None


class PipelineMetrics(BaseModel):
    runs_total: int
    last_run: RunCounts | None
    extraction_coverage: float | None   # claims / requirement_sentences
    rule_share: float | None
    llm_assist_share: float | None
    findings_by_verdict: dict[Verdict, int]
    findings_by_type: dict[ContradictionType, int]
    findings_by_severity: dict[Severity, int]
    stage_timings: list[StageTiming]


class LlmTaskStats(BaseModel):
    task: LlmTask
    calls: int
    failures: int
    cache_hits: int


class LlmMetrics(BaseModel):
    calls: int
    failures: int
    retries: int
    cache_hits: int
    tokens_in: int | None
    tokens_out: int | None
    latency_ms_p50: int | None
    latency_ms_p95: int | None
    schema_valid_rate: float | None
    rejected_by_verifier: int
    cost_rub: float | None              # только если есть прайс
    models: list[str]
    by_task: list[LlmTaskStats]


class RuleDecisionStats(BaseModel):
    rule: RuleId
    accepted: int
    rejected: int
    edited: int


class DecisionMetrics(BaseModel):
    accepted: int
    rejected: int
    edited: int
    by_rule: list[RuleDecisionStats]


class AdminMetrics(BaseModel):
    generated_at: datetime
    run_id: str | None
    run_quality: QualityReport | None = None  # сравнение находок этого запуска с эталоном
    run_benchmark: PairBenchmark | None = None  # оценка пар по разметке документов этого запуска
    quality: list[QualityReport]        # карточки синтетических наборов A/B
    evidence: QualityEvidence | None   # выборочные проверки исходных PDF
    controlled: ControlledQuality | None  # бинарная оценка пар фрагментов
    benchmarks: list[PairBenchmark]       # итоги и все TP/FP/FN двух размеченных корпусов
    pipeline: PipelineMetrics
    llm: LlmMetrics
    decisions: DecisionMetrics
```

**Кто что пишет:**
- `StageRecord` — `DocumentService` и `AnalysisService` (Максим);
- `LLMCallRecord` — шлюз LLM (Пашок) через `TelemetrySink`, который ему передают в конструктор;
- `QualityReport` — `eval/metrics.py` (Пашок);
- API читает результаты и действия эксперта из SQLite. Поля `llm`, `decisions`, распределения находок и замеры этапов относятся к `run_id` в ответе. Решения учитывают все действия в журнале запуска. Для каждого этапа указаны последнее измерение и перцентили внутри запуска. Время предварительной загрузки и старые события без идентификатора пропускаются. Сервис восстанавливает историю событий из JSONL в `DATA_DIR/telemetry/` при старте. Поле `pipeline.runs_total` содержит общее число запусков.
- Для `run_quality` API сверяет фактические карточки завершённого запуска с `gold.json` встроенного комплекта `demo`, `set_A` или `set_B`. Полный набор SHA-256 должен совпасть, метаданные документов должны соответствовать исходным, а состояние редакций на дату проверки — состоянию на 6 декабря 2026 года, для которого составлены эталоны. Переименование файлов и порядок загрузки допускаются. Цитаты сверяются по сохранённому тексту прогона. Для остальных запусков поле содержит `null`.
- Для `run_benchmark` API сверяет карточки явной замены выбранного завершённого запуска с [разметкой 42 оригиналов Росавиации](../eval/directive-quality/README.md). SHA-256 каждого PDF из снимка должен совпасть с одним из оригиналов. Разрешено выбрать часть корпуса и переименовать файлы. Учитываются прямые полные отмены между выбранными директивами в указанном в оригинале направлении. Совпадение даёт TP, лишняя или повторная карточка даёт FP, пропущенная пара даёт FN. В `cases` указаны документы и цитаты, для выданной карточки сохраняется её номер. `gold_sha256` идентифицирует ключ. Если ревизия сборки запуска не записана, `revision` содержит пустую строку.
- Для Markdown комплекта организатора `run_benchmark.source_kind` равен `organizer_pack`. API распознаёт файлы по SHA-256, проверяет сохранённый текст и использует [разметку команды](../eval/expert-pack/README.md). Для подмножества остаются только пары, у которых оба пункта загружены. Вердикт о конфликте получает один TP, когда совпадают обе стороны, адреса цитат, числа и единицы. Порядок сторон произвольный. Ошибочная или повторная карточка конфликта даёт FP, пропущенная размеченная пара даёт FN. В `cases` возвращаются имена файлов и ссылки на их текст в снимке этой проверки. Если эталонная цитата не совпадает с текстом по своему адресу, оценка недоступна.
- Для смеси с неизвестным документом, дублирующихся оригиналов, неполного снимка, изменённых метаданных или несовместимой даты поле `run_benchmark` равно `null`. На дату анализа все выбранные директивы должны быть выпущены, а состояние дат редакций совпадать с эталонной датой. Если в пригодной выборке нет размеченных отмен, FN и TP равны нулю, полнота не определена. При отсутствии карточек явной замены точность также не определена.
- Архивное поле `quality` берётся из `eval/results/latest.json`, при отсутствии файла — из `eval/checkpoint/regression-quality.json`. Поля `evidence` и `controlled` читаются из `real-quality.json` и `controlled-quality.json` в том же каталоге контрольных результатов.
- `llm.calls` и `by_task[].calls` считают обращения к провайдеру. Попадания в кэш учитываются отдельно в `cache_hits`. Сумма входных или выходных токенов доступна, когда провайдер вернул соответствующий счётчик для каждого обращения. При отсутствии использованного в находках ответа модели `llm_invariance` и `run_quality.verdict_invariance` равны `null`.

В `benchmarks` каждый корпус содержит дату, ревизию, хеш ключа, объём данных и строки `cases` с исходом `tp`, `fp` или `fn`. Для каждой стороны доступны имя файла, место, цитата, контрольная сумма и ссылка на источник при наличии. Счётчики проверяются по строкам. Для двух задач действуют разные критерии зачёта, отдельно описанные в [методике](../eval/README.md).

**Как eval считает совпадение.** Находка совпадает с записью `gold.json`, если:
- совпала пара (файл, пункт) без учёта порядка;
- совпал `verdict`;
- для `verdict=version` совпал и `subtype`.

Каждая эталонная запись засчитывается один раз. Precision = совпавшие / все выданные карточки. Recall = совпавшие / все записи `gold.json`. В разбивке по типам дополнительно требуется совпадение типа. Лишний дубль увеличивает FP. Для бинарных сценариев из `controlled` единицей подсчёта служит пара фрагментов. Precision = TP / (TP + FP), recall = TP / (TP + FN). Нулевой знаменатель означает отсутствие измеримой доли. В `evidence` каждый показатель содержит собственные `matched`, `total` и описание критерия. [Источники и границы оценки](../eval/README.md)

## 8. Конфигурация

YAML в `backend/config/`. Владелец — Пашок, кроме ключевых слов типов документов (Саня).

```yaml
# hierarchy.yaml
levels: {normative: 1, standard: 2, regulation: 3, instruction: 4}
doc_type_keywords:            # по шапке и обозначению → DocType
  normative: ["норматив", "нормы", "ФАП", "АП-"]
  standard: ["ГОСТ", "СТО", "стандарт"]
  regulation: ["регламент"]
  instruction: ["инструкция"]
  notice: ["извещение"]

# rules.yaml
limits_differ_is_conflict: true   # «не более 0,5» vs «не более 0,8» → conflict/limits_differ
term_similarity_threshold: 0.5
term_gray_zone: [0.4, 0.6]        # границы для вспомогательной оценки, сейчас сравнение локальное
same_subject_fuzzy: 0.6           # rapidfuzz, порог совпадения объекта

# severity.yaml
high: ["ресурс", "интервал", "периодичность", "допуск", "зазор", "момент затяжки", "предельн", "толщина"]
medium: ["масса", "давление"]
by_type: {modality: high, terminology: medium, reference: medium}
default: low
```

Действующие настройки шлюз читает из [AppSettings](../backend/src/sbornik/settings.py). Для внешней модели нужны URL совместимого API, ключ и имя модели. Значения для запасной модели, повторных попыток и дискового кэша в `backend/config/llm.yaml` зарезервированы для дальнейшей реализации.

| Переменная | Что |
|---|---|
| `YANDEX_BASE_URL` | адрес API, по умолчанию Yandex AI Studio |
| `YANDEX_API_KEY` | ключ сервиса, также принимается `OPENAI_API_KEY` |
| `LLM_MODEL` | идентификатор модели, выданный сервисом |
| `LLM_MODE` | `off` по умолчанию. Режим `online` разрешает выбор стиля для встроенного синтетического демо и распознавание цели вопроса на открытой проверке. В `offline` сервис работает без сети. |
| `LLM_TIMEOUT_S` | время ожидания одного запроса в секундах |
| `DATA_DIR` | каталог базы SQLite, загрузок, черновиков и файлов телеметрии. Локально по умолчанию `backend/data`, в Docker — `/data`. |

## 9. Сервис выгрузки `exporter`

Отдельный сервис в папке `exporter/` (владелец — Максим). Собирает архив с итогами проверки: отчёт и, по желанию, копии документов с принятыми правками. Сам ничего не анализирует: данные берёт у бэкенда по HTTP, копии читает из общего тома `data` (только чтение).

| Метод и путь | Запрос | Ответ | Коды |
|---|---|---|---|
| `GET /api/exports/health` | — | `{status: "ok"}` | 200 |
| `GET /api/exports/{run_id}` | query: `report` — один или несколько из `json`, `html`, `docx` (повторяется: `?report=json&report=html`, по умолчанию `html`); `include` — ноль или несколько из `drafts`, `diffs` (повторяется: `?include=drafts&include=diffs`) | `application/zip` | 200; 404 — запуск не найден; 409 — анализ не завершён; 422 — неизвестный формат или часть; 502 — бэкенд недоступен |

Каждый выбранный формат отчёта лежит в своей папке. Повтор формата в запросе не создаёт второй папки.

**Состав архива.** Архив всегда содержит одну корневую папку с тем же именем, даже если файл в ней один:

```
Сверка_demo1_normativ_demo2_reglament_2026-12-06.zip
└── Сверка_demo1_normativ_demo2_reglament_2026-12-06/
    ├── json/отчёт.json                      report=json
    ├── html/отчёт.html                      report=html
    ├── docx/отчёт.docx                      report=docx
    ├── согласованные/<имя>.согласовано.txt  include=drafts
    ├── согласованные/сканы_без_копии.txt    include=drafts и есть правки в скане
    └── diff/<имя>.diff                      include=diffs
```

Копии и diff собирает `POST /api/analyses/{run_id}/draft` бэкенда. Они есть только у документов, в которые внесены принятые правки. Если правок нет, папок `согласованные/` и `diff/` в архиве нет.

Для ручной правки можно отредактировать предложенную команду «заменить … на …» или ввести исходную цитату с новым значением. Например, при исходном «Масса груза — 11 кг.» текст решения «Масса груза — 8 кг.» меняет только этот фрагмент в копии. Свободный комментарий сохраняется в журнале. В HTML и DOCX видны решение по находке и итоговый текст эксперта.

**Сканы.** У документа с непустым `Document.ocr_pages` (страницы PDF, текст которых получен OCR) согласованная копия не собирается: распознанный текст может отличаться от оригинала. Для такого документа в архив идут только отчёт и diff, а в `согласованные/сканы_без_копии.txt` перечислены файлы и страницы OCR.

**Имя архива и папки:** `Сверка_<документы>_<analysis_date>`.

- `<документы>` — имена файлов запуска без расширения, в порядке `doc_ids`, через `_`. Каждое имя обрезается до 40 символов.
- Если документов больше трёх, берутся первые три и добавляется `_и_ещё_<N>`.
- Пробелы и символы `\ / : * ? " < > |` заменяются на `_`, повторы `_` схлопываются.
- `Content-Disposition: attachment; filename="sbornik_<run_id>.zip"; filename*=UTF-8''<имя>.zip` — браузер берёт русское имя из `filename*`.

**Расширение.** Части архива зарегистрированы в `exporter/src/sbornik_exporter/parts.py`. Новая часть — класс с полем `key` и методом `collect(context) -> list[ArchiveFile]`, добавленный в реестр `PARTS`. Новый формат отчёта — строка в `REPORT_FORMATS`; его папка называется по ключу формата.

**Окружение:** `BACKEND_URL` (по умолчанию `http://localhost:8000`), `DATA_DIR` — та же папка данных, что у бэкенда (по умолчанию `../backend/data`). Порт 8001. nginx отдаёт `/api/exports/` сервису, остальное `/api/` — бэкенду.
