import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, useMocks } from '../api/client'
import { analysisFailureText, RULE_LABELS, RUN_STATUS_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { components } from '../api/schema'
import type { AdminMetrics } from '../api/types'
import { QualityBenchmarks } from '../components/QualityBenchmarks'
import { RunMetricsOverview } from '../components/RunMetricsOverview'
import { TimingChart } from '../components/TimingChart'
import { PageFrame } from '../components/PageFrame'
import { useSelectedRun } from './useSelectedRun'
import './WorkspacePages.css'

type Schemas = components['schemas']
type QualityReport = Schemas['QualityReport']
type TypeQuality = Schemas['TypeQuality']
type QualityEvidence = NonNullable<AdminMetrics['evidence']>
type EvidenceDataset = QualityEvidence['datasets'][number]

const percentFormat = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 1 })

function percent(value: number | null): string {
  return value == null ? '—' : percentFormat.format(value)
}

const ACCEPTANCE_THRESHOLD = 0.8

const STAGE_LABELS: Record<Schemas['Stage'], string> = {
  parse: 'Разбор файлов',
  extract: 'Извлечение утверждений',
  pair: 'Сопоставление',
  check: 'Проверки',
  resolve: 'Правила R1–R6',
  explain: 'Тексты правок',
  export: 'Экспорт',
}

const LLM_TASK_LABELS: Record<Schemas['LlmTask'], string> = {
  extraction_assist: 'Страховка извлечения',
  same_subject: '«Тот же объект?»',
  definition_equivalence: 'Равенство определений',
  explanation: 'Перефраз правки',
  help_answer: 'Ответы в «Помощи»',
}

const RUN_COUNT_LABELS: Record<keyof Schemas['RunCounts'], string> = {
  documents: 'Документы',
  blocks: 'Блоки текста',
  requirement_sentences: 'Предложения-требования',
  claims: 'Утверждения',
  claims_llm_assist: 'Из них через LLM',
  candidate_pairs: 'Пары-кандидаты',
  findings: 'Находки',
}

function count(value: number | null | undefined): string {
  return value == null ? '—' : value.toLocaleString('ru-RU')
}

function duration(ms: number | null | undefined): string {
  return ms === 0 ? '< 1' : count(ms)
}

function belowThreshold(value: number | null | undefined): boolean {
  return value != null && value < ACCEPTANCE_THRESHOLD
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section className="corpus-ui-panel corpus-dashboard-panel" aria-labelledby={id}>
      <div className="corpus-ui-panel-head"><h2 id={id}>{title}</h2></div>
      <div className="corpus-dashboard-body">{children}</div>
    </section>
  )
}

function Tiles({ items }: { items: ([string, string, boolean?] | null)[] }) {
  return (
    <dl className="tiles">
      {items.filter(item => item !== null).map(([label, value, warn]) => (
        <div key={label} className={warn ? 'tile tile--warn' : 'tile'}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function EvidenceDatasetPanel({ dataset }: { dataset: EvidenceDataset }) {
  const titleId = `evidence-${dataset.id}`
  return <section className="quality-dataset" aria-labelledby={titleId}>
    <header className="quality-dataset-title">
      <h3 id={titleId}>{dataset.dataset}</h3>
      <span className="quality-meta">Документов {count(dataset.documents)} · Страниц {count(dataset.pages)}</span>
    </header>
    {dataset.measures.length > 0 && <figure className="quality-chart">
      <figcaption>Доля успешных проверок по разметке</figcaption>
      <div className="quality-axis" aria-hidden="true">
        {[0, 25, 50, 75, 100].map(tick => <span key={tick}>{tick} %</span>)}
      </div>
      <dl className="quality-measures">
        {dataset.measures.map(measure => <div key={measure.label} className="quality-measure">
          <dt>{measure.label}</dt>
          {measure.total > 0 ? <dd>
            <strong>{percent(measure.matched / measure.total)}</strong>
            <small>{count(measure.matched)} из {count(measure.total)}</small>
            <div className="quality-track" aria-hidden="true">
              <span style={{ width: `${100 * measure.matched / measure.total}%` }}/>
            </div>
          </dd> : <dd className="quality-empty">Нет наблюдений</dd>}
        </div>)}
      </dl>
    </figure>}
    <details className="quality-details">
      <summary>Как считали показатели</summary>
      <p className="quality-scope">{dataset.scope}</p>
      <dl className="quality-method">
        {dataset.measures.map(measure => <div key={measure.label}><dt>{measure.label}</dt><dd>{measure.description}</dd></div>)}
      </dl>
    </details>
    {dataset.examples.length > 0 && <details className="quality-details">
      <summary>Примеры из проверки ({dataset.examples.length})</summary>
      {dataset.examples.map(example => <section key={example.label} className="quality-example">
        <h4>{example.label}</h4>
        <dl><dt>По разметке</dt><dd>{example.expected}</dd><dt>Результат программы</dt><dd>{example.observed}</dd></dl>
      </section>)}
    </details>}
  </section>
}

function DocumentEvidence({ evidence }: { evidence: AdminMetrics['evidence'] }) {
  return <Section id="document-evidence" title="Проверка на реальных документах">
    {evidence && evidence.datasets.length > 0 ? <>
      <p className="quality-metadata">
        <span>Замер <time dateTime={evidence.evaluated_at}>{new Date(evidence.evaluated_at).toLocaleDateString('ru-RU')}</time></span>
        <span>Версия <code>{evidence.revision.slice(0, 7)}</code></span>
        <span>{evidence.llm_mode === 'off' ? 'Без LLM' : `Режим LLM · ${evidence.llm_mode}`}</span>
      </p>
      <p className="quality-scope">Разметка охватывает отдельные факты и пары пунктов. Общая точность и полнота поиска противоречий по всем страницам PDF неизвестны.</p>
      <div className="quality-datasets">{evidence.datasets.map(dataset => <EvidenceDatasetPanel key={dataset.id} dataset={dataset}/>)}</div>
    </> : <p>Результаты проверки на реальных документах пока недоступны.</p>}
  </Section>
}

function QualityRow({ label, quality }: { label: string; quality: TypeQuality }) {
  const warn = belowThreshold(quality.precision) || belowThreshold(quality.recall)
  return (
    <tr className={warn ? 'row--warn' : undefined}>
      <th scope="row">{label}</th>
      <td>{count(quality.tp)}</td>
      <td>{count(quality.fp)}</td>
      <td>{count(quality.fn)}</td>
      <td>{percent(quality.precision)}</td>
      <td>{percent(quality.recall)}</td>
      <td>{percent(quality.f1)}</td>
    </tr>
  )
}

function ClassificationScore({ label, matched, total, value, basis, misses }: {
  label: string; matched: number; total: number; value: number | null; basis: string; misses: string
}) {
  return <div className="regression-score">
    <span>{label}</span>
    <strong>{percent(value)}</strong>
    {total > 0 ? <>
      <small>{count(matched)} из {count(total)} {basis}</small>
      <div className="regression-track" aria-hidden="true"><span style={{ width: `${100 * matched / total}%` }}/></div>
      <small className="regression-misses">{misses} · {count(total - matched)}</small>
    </> : <small>Нет наблюдений</small>}
  </div>
}

function ControlledSection({ report }: { report: AdminMetrics['controlled'] }) {
  if (!report) return null
  const issued = report.tp + report.fp
  return <Section id="controlled-pairs" title="Проверка обнаружения противоречий">
    <h3>{report.dataset}</h3>
    <p className="quality-metadata"><span>Замер <time dateTime={report.evaluated_at}>{new Date(report.evaluated_at).toLocaleDateString('ru-RU')}</time></span>
      <span>Версия <code>{report.revision.slice(0, 7)}</code></span>
      <span>Конфликтных пар {count(report.positives)} · Контрольных без конфликта {count(report.negatives)}</span>
    </p>
    <p className="quality-scope">{report.scope}</p>
    <div className="controlled-results">
      <div className="regression-scores">
        <ClassificationScore label="Точность (precision)" matched={report.tp} total={issued}
          value={issued > 0 ? report.tp / issued : null} basis="срабатываний" misses="Ложные тревоги"/>
        <ClassificationScore label="Полнота (recall)" matched={report.tp} total={report.positives}
          value={report.positives > 0 ? report.tp / report.positives : null} basis="конфликтов" misses="Пропущено"/>
      </div>
      <table className="controlled-matrix">
        <caption>Исходы контрольных пар</caption>
        <thead><tr><th scope="col">По разметке</th><th scope="col">Сигнал выдан</th><th scope="col">Сигнала нет</th></tr></thead>
        <tbody>
          <tr><th scope="row">Есть конфликт</th><td className="matrix-match">{count(report.tp)}</td><td className="matrix-error">{count(report.fn)}</td></tr>
          <tr><th scope="row">Нет конфликта</th><td className="matrix-error">{count(report.fp)}</td><td className="matrix-match">{count(report.tn)}</td></tr>
        </tbody>
      </table>
    </div>
  </Section>
}

function QualityReportCard({ report }: { report: QualityReport }) {
  const { overall } = report
  const invariance = report.verdict_invariance == null ? 'Не проверялось' : report.verdict_invariance ? 'Совпадают' : 'Расходятся'
  return <article className="regression-report">
    <h3>{report.dataset}</h3>
    <div className="regression-scores">
      <ClassificationScore label="Точность (precision)" matched={overall.tp} total={overall.tp + overall.fp}
        value={overall.precision} basis="выданных" misses="Лишние"/>
      <ClassificationScore label="Полнота (recall)" matched={overall.tp} total={overall.tp + overall.fn}
        value={overall.recall} basis="эталонных" misses="Пропущено"/>
    </div>
    <details className="quality-details">
      <summary>По типам и вердиктам</summary>
      <div className="corpus-dashboard-scroll"><table className="metrics__table erp-grid">
        <caption>Совпадения по пунктам и вердикту · {new Date(report.evaluated_at).toLocaleDateString('ru-RU')}{report.commit && <> · <code>{report.commit.slice(0, 7)}</code></>}</caption>
        <thead><tr>
          <th scope="col">Тип</th><th scope="col">Найдено верно</th><th scope="col">Лишние</th><th scope="col">Пропущено</th>
          <th scope="col">Точность</th><th scope="col">Полнота</th><th scope="col">F1</th>
        </tr></thead>
        <tbody>
          {report.per_type.map(quality => <QualityRow key={quality.type} label={quality.type ? TYPE_LABELS[quality.type] : '—'} quality={quality}/>)}
          <QualityRow label="Всего" quality={overall}/>
        </tbody>
      </table></div>
      <Tiles items={[
        ['Точность цитат', percent(report.citation_exactness), report.citation_exactness != null && report.citation_exactness < 1],
        ['Вердикт «не противоречие»', percent(report.compatible_accuracy)],
        ['Вердикт «редакция»', percent(report.version_accuracy)],
        ['Вердикты с LLM и без', invariance, report.verdict_invariance === false],
      ]}/>
    </details>
  </article>
}

function RegressionSection({ reports }: { reports: QualityReport[] }) {
  return <Section id="regression" title="Регрессионные тесты на синтетике">
    {reports.length > 0 ? <>
      <p className="quality-scope">Эталонные пары и ответы заданы заранее. На этих наборах команда проверяет изменения правил. Целевой порог точности и полноты — 80 %.</p>
      {reports.map(report => <QualityReportCard key={report.dataset} report={report}/>)}
    </> : <p>Для оценки синтетических наборов set_A и set_B запустите <code>make eval</code>.</p>}
  </Section>
}

function Breakdown<K extends string>({ title, values, labels }: {
  title: string
  values: Record<string, number>
  labels: Record<K, string>
}) {
  const entries = Object.entries(values).filter(([, value]) => value > 0)
  if (!entries.length) return null
  return <div className="breakdown">
    <h3>{title}</h3>
    <ul>{entries.map(([key, value]) => <li key={key}>
      <span>{labels[key as K] ?? key}</span><b>{value}</b>
    </li>)}</ul>
  </div>
}

function PipelineSection({ pipeline, elapsedMs, documents }: {
  pipeline: AdminMetrics['pipeline']
  elapsedMs: number | null
  documents?: number
}) {
  const counts: Partial<Schemas['RunCounts']> = pipeline.last_run ?? {
    documents, findings: Object.values(pipeline.findings_by_verdict).reduce((sum, total) => sum + total, 0),
  }
  const timings = pipeline.stage_timings.filter(timing => timing.last_ms != null)
  return (
    <Section id="pipeline" title="Конвейер">
      <Tiles
        items={(Object.keys(RUN_COUNT_LABELS) as (keyof typeof RUN_COUNT_LABELS)[])
          .filter(key => counts[key] != null)
          .map(key => [RUN_COUNT_LABELS[key], count(counts[key])])}
      />
      <Tiles items={[
        elapsedMs == null ? null : ['От запуска до завершения, мс', duration(elapsedMs)],
        pipeline.extraction_coverage == null ? null : ['Утверждений на предложение-требование', count(pipeline.extraction_coverage)],
        pipeline.rule_share == null ? null : ['Доля утверждений из правил', percent(pipeline.rule_share)],
        pipeline.llm_assist_share == null ? null : ['Доля утверждений через LLM', percent(pipeline.llm_assist_share)],
      ]}/>
      <div className="breakdowns">
        <Breakdown title="По вердиктам" values={pipeline.findings_by_verdict} labels={VERDICT_LABELS} />
        <Breakdown title="По типам" values={pipeline.findings_by_type} labels={TYPE_LABELS} />
        <Breakdown title="По критичности" values={pipeline.findings_by_severity} labels={SEVERITY_LABELS} />
      </div>
      {timings.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table erp-grid">
          <caption className="muted">Время этапов, мс</caption>
          <thead>
            <tr>
              <th>Этап</th>
              <th>Последнее измерение, мс</th>
            </tr>
          </thead>
          <tbody>
            {timings.map((timing) => (
              <tr key={timing.stage}>
                <td>{STAGE_LABELS[timing.stage]}</td>
                <td>{duration(timing.last_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Section>
  )
}

function LlmSection({ llm }: { llm: AdminMetrics['llm'] }) {
  if (!llm.calls && !llm.cache_hits && !llm.rejected_by_verifier) {
    return <Section id="llm" title="LLM"><p>Для этой проверки вызовов модели не зарегистрировано.</p></Section>
  }
  const tasks = llm.by_task.filter(task => task.calls > 0 || task.cache_hits > 0)
  return (
    <Section id="llm" title="LLM">
      <p className="muted">
        Код определяет вердикт. Здесь показаны фактические вызовы модели по задачам.
        {llm.models.length > 0 && <> Модели: {llm.models.join(', ')}.</>}
      </p>
      <Tiles
        items={[
          ['Вызовы', count(llm.calls)],
          ['Ошибки', count(llm.failures), llm.failures > 0],
          ['Повторы', count(llm.retries)],
          ['Из кэша', count(llm.cache_hits)],
          llm.tokens_in == null && llm.tokens_out == null ? null : ['Токены на вход / выход', `${count(llm.tokens_in)} / ${count(llm.tokens_out)}`],
          llm.latency_ms_p50 == null && llm.latency_ms_p95 == null ? null : ['Задержка p50 / p95, мс', `${count(llm.latency_ms_p50)} / ${count(llm.latency_ms_p95)}`],
          llm.schema_valid_rate == null ? null : ['Ответы по схеме', percent(llm.schema_valid_rate)],
          ['Отклонено проверкой кода', count(llm.rejected_by_verifier)],
        ]}
      />
      {tasks.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table erp-grid">
          <thead>
            <tr>
              <th>Задача</th>
              <th>Вызовы</th>
              <th>Ошибки</th>
              <th>Из кэша</th>
            </tr>
          </thead>
          <tbody>
            {tasks.map((task) => (
              <tr key={task.task}>
                <td>{LLM_TASK_LABELS[task.task]}</td>
                <td>{task.calls}</td>
                <td>{task.failures}</td>
                <td>{task.cache_hits}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Section>
  )
}

function DecisionsSection({ decisions, runId }: { decisions: AdminMetrics['decisions']; runId: string }) {
  if (!(decisions.accepted + decisions.rejected + decisions.edited)) {
    return <Section id="decisions" title="Решения эксперта"><p>В журнале этой проверки пока нет решений.</p></Section>
  }
  const rules = decisions.by_rule.filter((rule) => rule.accepted + rule.rejected + rule.edited > 0)
  return (
    <Section id="decisions" title="Решения эксперта">
      <p className="muted">Счётчики учитывают каждое действие, записанное в журнал этой проверки.</p>
      <Tiles
        items={[
          ['Принято', count(decisions.accepted)],
          ['Отклонено', count(decisions.rejected)],
          ['Изменено', count(decisions.edited)],
        ]}
      />
      {rules.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table erp-grid">
          <thead>
            <tr>
              <th>Правило</th>
              <th>Принято</th>
              <th>Отклонено</th>
              <th>Изменено</th>
            </tr>
          </thead>
          <tbody>
            {rules.map((rule) => (
              <tr key={rule.rule}>
                <td>{RULE_LABELS[rule.rule]}</td>
                <td>{rule.accepted}</td>
                <td>{rule.rejected}</td>
                <td>{rule.edited}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      <p>
        <Link to={'/journal?run=' + encodeURIComponent(runId)}>Открыть журнал решений</Link>
      </p>
    </Section>
  )
}

const overview = { href: '#overview', label: 'Текущая проверка', sections: ['#overview'] }
const technical = { href: '#pipeline', label: 'Технические показатели', sections: ['#pipeline', '#llm', '#decisions', '#run-quality'] }
const archiveViews = [
  { href: '#benchmarks', label: 'Эталонные корпуса', sections: ['#benchmarks'] },
  { href: '#document-evidence', label: 'Диагностика на эталонах', sections: ['#document-evidence', '#regression', '#controlled-pairs'] },
  { href: '#speed', label: 'Тест скорости TXT', sections: ['#speed'] },
]

export function AdminPage() {
  const { hash, search } = useLocation()
  const navigate = useNavigate()
  const view = [overview, technical, ...archiveViews].find(item => item.sections.includes(hash)) ?? overview
  const live = view === overview || view === technical
  const { runs, runId, selectedRun, runSearch } = useSelectedRun(live)
  const status = selectedRun?.status
  const unfinished = status === 'queued' || status === 'running'
  const metrics = useQuery({
    queryKey: ['admin-metrics', runId, status],
    queryFn: () => api.getAdminMetrics(runId),
    enabled: runs.isSuccess && (!live || (!unfinished && status !== 'failed' && !!runId)),
  })
  const elapsedMs = selectedRun?.finished_at
    ? Date.parse(selectedRun.finished_at) - Date.parse(selectedRun.created_at) : null

  function selectRun(id: string) {
    const params = new URLSearchParams(search)
    params.set('run', id)
    void navigate({ search: params.toString(), hash })
  }

  return (
    <PageFrame title="Метрики" className="corpus-ui-metrics" actions={runs.data?.length ? <>
      {live && <label className="erp-filter">Проверка
        <select value={runId} onChange={event => selectRun(event.target.value)}>
          {runId && !selectedRun && <option value={runId}>{runId}</option>}
          {runs.data?.map(run => <option key={run.run_id} value={run.run_id}>
            {run.run_id} · {RUN_STATUS_LABELS[run.status]}
          </option>)}
        </select>
      </label>}
      {selectedRun && <Link className="erp-btn" to={'/findings?run=' + encodeURIComponent(selectedRun.run_id)}>
        Открыть результаты {selectedRun.run_id}
      </Link>}
    </> : undefined}>
      {useMocks && <p className="quality-demo-note">Открыт демонстрационный режим. Показаны примеры данных для интерфейса.</p>}
      <nav className="quality-nav" aria-label="Разделы метрик">
        {[overview, technical].map(item => <Link key={item.href} to={{ search: runSearch, hash: item.href }} aria-current={view === item ? 'page' : undefined}>
          {item.label}
        </Link>)}
        <Link to={{ search: runSearch, hash: '#benchmarks' }} aria-current={live ? undefined : 'page'}>Контрольные испытания</Link>
      </nav>
      {(runs.isLoading || metrics.isLoading) && <p role="status">Загружаем метрики…</p>}
      {(runs.error || metrics.error) && <div className="corpus-ui-feedback" role="alert">
        <p>Не удалось загрузить метрики. {(runs.error ?? metrics.error)?.message}</p>
        <button className="corpus-ui-link" type="button" onClick={() => runs.error ? runs.refetch() : metrics.refetch()}>Повторить</button>
      </div>}
      {live && runs.isSuccess && !runId && <p>Проверок документов пока нет. <Link to="/documents">Начать проверку</Link></p>}
      {live && unfinished && <p role="status">Проверка {RUN_STATUS_LABELS[status]}. Метрики появятся после завершения.</p>}
      {live && status === 'failed' && <p role="alert">{analysisFailureText(selectedRun?.error)}</p>}
      {metrics.isSuccess && view === overview && runId && !unfinished && status !== 'failed' &&
        <RunMetricsOverview key={runId} metrics={metrics.data} runId={runId}/>}
      {metrics.isSuccess && view === technical && runId && !unfinished && status !== 'failed' && <>
        <PipelineSection pipeline={metrics.data.pipeline} elapsedMs={elapsedMs} documents={selectedRun?.doc_ids.length}/>
        {metrics.data.run_quality && <Section id="run-quality" title="Качество на учебном комплекте">
          <QualityReportCard report={metrics.data.run_quality}/>
        </Section>}
        <LlmSection llm={metrics.data.llm}/>
        <DecisionsSection decisions={metrics.data.decisions} runId={runId}/>
      </>}
      {metrics.isSuccess && !live && <>
        <p className="quality-scope">Здесь опубликованы результаты отдельных контрольных испытаний. У каждого замера указаны набор данных и версия программы.</p>
        <nav className="quality-nav" aria-label="Контрольные испытания">{archiveViews.map(item =>
          <Link key={item.href} to={{ search: runSearch, hash: item.href }} aria-current={view === item ? 'page' : undefined}>{item.label}</Link>
        )}</nav>
        {view.href === '#benchmarks' && <QualityBenchmarks reports={metrics.data.benchmarks}/>}
        {view.href === '#document-evidence' && <>
          <DocumentEvidence evidence={metrics.data.evidence}/>
          <ControlledSection report={metrics.data.controlled}/>
          <RegressionSection reports={metrics.data.quality}/>
        </>}
        {view.href === '#speed' && <Section id="speed" title="Время обработки TXT"><TimingChart/></Section>}
      </>}
    </PageFrame>
  )
}
