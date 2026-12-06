import { useRef, useState } from 'react'
import type { AdminMetrics } from '../api/types'
import { RunDocumentText } from './RunMetricSources'

type Benchmark = NonNullable<AdminMetrics['benchmarks']>[number]
type Source = Benchmark['cases'][number]['left']

const outcomes = [
  { code: 'tp', label: 'Верно найдено' },
  { code: 'fp', label: 'Ложных тревог' },
  { code: 'fn', label: 'Пропущено' },
] as const
const plurals = new Intl.PluralRules('ru-RU')
const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 1 })

const metricLabels = {
  precision: {
    title: 'Точность · precision', one: 'выданной пары', many: 'выданных пар', empty: 'Система не выдала пар',
  },
  recall: {
    title: 'Полнота · recall', one: 'эталонной пары', many: 'эталонных пар', empty: 'В разметке нет целевых пар',
  },
}

function Score({ metric, hits, total }: { metric: keyof typeof metricLabels; hits: number; total: number }) {
  const labels = metricLabels[metric]
  return <div className="benchmark-score">
    <dt>{labels.title}</dt>
    <dd>{total > 0 ? <>
      <strong>{percent.format(hits / total)}</strong>
      <span className="benchmark-track" aria-hidden="true"><i style={{ width: `${100 * hits / total}%` }}/></span>
      <small>{hits} из {total} {plurals.select(total) === 'one' ? labels.one : labels.many}</small>
    </> : <>
      <strong className="benchmark-undefined">Не определена</strong>
      <small>{labels.empty}</small>
    </>}</dd>
  </div>
}

function Passage({ source, runId }: { source: Source; runId?: string }) {
  const [open, setOpen] = useState(false)
  const url = source.url
  const snapshot = url?.match(/^\/api\/documents\/(DOC-\d+)\/text\?run_id=(RUN-\d+)$/)
  const allowed = url && (/^https?:\/\//i.test(url) || /^\/api\/admin\/benchmark-sources\/[a-f0-9]{64}\.(pdf|md)(#page=\d+)?$/.test(url))
  const linkLabel = source.file.toLowerCase().endsWith('.pdf') ? 'Открыть PDF' : 'Открыть исходник'
  return <figure className="benchmark-passage">
    <figcaption>
      <strong>{source.file}</strong><span>{source.location}</span>
      {allowed && <a href={url} target="_blank" rel="noreferrer" aria-label={linkLabel + ' · ' + source.file}>{linkLabel}</a>}
    </figcaption>
    <blockquote>{source.quote}</blockquote>
    {snapshot && runId === snapshot[2] && <details onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>Открыть текст из проверки</summary>
      {open && <RunDocumentText docId={snapshot[1]} runId={runId}/>}
    </details>}
  </figure>
}

export function BenchmarkPairs({ report, showCounts = true, runId }: { report: Benchmark; showCounts?: boolean; runId?: string }) {
  const [selected, setSelected] = useState(0)
  const drilldown = useRef<HTMLDetailsElement>(null)
  function showOutcome(outcome: Benchmark['cases'][number]['outcome']) {
    const index = report.cases.findIndex(row => row.outcome === outcome)
    if (index >= 0 && drilldown.current) {
      setSelected(index)
      drilldown.current.open = true
    }
  }
  const pair = report.cases[selected] ?? report.cases[0]
  return <>
    {showCounts && <div className="benchmark-counts">
      {outcomes.map(({ code, label }) => report[code] > 0
        ? <button type="button" key={code} onClick={() => showOutcome(code)}>{label} <b>{report[code]}</b></button>
        : <span key={code}>{label} <b>0</b></span>)}
    </div>}
    {pair && <details ref={drilldown} className="benchmark-drilldown">
      <summary><span>Разобрать пары ({report.cases.length})</span>
        {!showCounts && <small className="benchmark-outcomes">Подтверждено {report.tp} · Ложных тревог {report.fp} · Пропущено {report.fn}</small>}
      </summary>
      <label>Пара документов
        <select value={selected} onChange={event => setSelected(Number(event.target.value))}>
          {outcomes.filter(({ code }) => report[code] > 0).map(({ code, label }) =>
            <optgroup key={code} label={label}>
              {report.cases.map((row, i) => row.outcome === code && <option key={i} value={i}>
                {row.label}{runId && report.source_kind === 'organizer_pack' ? ` · ${row.left.file} ↔ ${row.right.file}` : ''}
              </option>)}
            </optgroup>)}
        </select>
      </label>
      <Passage key={'left-' + selected} source={pair.left} runId={runId}/>
      <Passage key={'right-' + selected} source={pair.right} runId={runId}/>
      <dl className="benchmark-verdict">
        <dt>По разметке</dt><dd>{pair.expected}</dd>
        <dt>Ответ программы</dt><dd>{pair.observed}</dd>
      </dl>
    </details>}
  </>
}

function BenchmarkCard({ report }: { report: Benchmark }) {
  const titleId = 'benchmark-' + report.id
  const official = report.source_kind === 'original_pdf'
  return <section className={'benchmark-card' + (official ? ' benchmark-pdf' : '')} aria-labelledby={titleId}>
    <header>
      <p className="benchmark-source">{official ? 'Оригинальные PDF Росавиации' : 'Учебный комплект организатора'}</p>
      <h3 id={titleId}>{report.title}</h3>
      <p className="benchmark-sample">Файлов {report.documents} · {official ? 'Обе директивы входят в выборку' : 'Пары пунктов по разметке команды'}</p>
    </header>
    <dl className="benchmark-scores">
      <Score metric="precision" hits={report.tp} total={report.tp + report.fp}/>
      <Score metric="recall" hits={report.tp} total={report.tp + report.fn}/>
    </dl>
    <BenchmarkPairs report={report}/>
    <details className="benchmark-method">
      <summary>Что проверяли</summary>
      <p>{report.scope}</p>
      <p className="quality-metadata"><span>Замер <time dateTime={report.evaluated_at}>{new Date(report.evaluated_at).toLocaleDateString('ru-RU')}</time></span>
        <span>Версия <code>{report.revision.slice(0, 7)}</code></span></p>
    </details>
  </section>
}

export function QualityBenchmarks({ reports }: { reports: AdminMetrics['benchmarks'] }) {
  return <section className="benchmark-overview" aria-labelledby="benchmarks">
    <h2 id="benchmarks">Точность и полнота поиска</h2>
    {reports?.length ? <>
      <p className="benchmark-intro">Точность показывает, сколько выданных пар подтвердилось. Полнота — сколько пар из разметки удалось найти.</p>
      <div className="benchmark-grid">{reports.map(report => <BenchmarkCard key={report.id} report={report}/>)}</div>
    </> : <p className="benchmark-intro">Для выбранных корпусов пока нет опубликованных замеров. Проверки отдельных этапов доступны в диагностике.</p>}
  </section>
}
