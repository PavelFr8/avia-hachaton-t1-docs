import { Link } from 'react-router-dom'
import type { AdminMetrics } from '../api/types'
import { BenchmarkPairs } from './QualityBenchmarks'
import { RunMetricSources } from './RunMetricSources'
import './RunMetricsOverview.css'

const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 2 })
const plural = new Intl.PluralRules('ru-RU')

function RunScore({ title, matches, total, basis, empty, meaning }: {
  title: string; matches: number; total: number; basis: [string, string]; empty: string; meaning: string
}) {
  return <div className="run-metric">
    <dt>{title}</dt>
    <dd><strong>{total ? percent.format(matches / total) : 'Не определена'}</strong>
      <span>{total ? `${matches} из ${total} ${plural.select(total) === 'one' ? basis[0] : basis[1]}` : empty}</span>
      <p>{meaning}</p>
    </dd>
  </div>
}

export function RunMetricsOverview({ metrics, runId }: { metrics: AdminMetrics; runId: string }) {
  const pdf = metrics.run_benchmark
  const synthetic = metrics.run_quality
  const score = pdf ?? synthetic?.overall
  const findings = Object.values(metrics.pipeline.findings_by_verdict).reduce((sum, n) => sum + n, 0)
  return <section className="corpus-ui-panel corpus-dashboard-panel" aria-labelledby="overview">
    <div className="corpus-ui-panel-head"><h2 id="overview">Показатели проверки</h2></div>
    <div className="corpus-dashboard-body run-overview">
      {pdf && <p className="run-score-scope"><strong>{pdf.title}</strong>
        <span>В проверке {pdf.documents} PDF. Команда отметила, какая директива отменяет какую. С этими парами сверяем находки.</span>
      </p>}
      {!pdf && synthetic && <p className="run-score-scope"><strong>Учебный комплект {synthetic.dataset}</strong>
        <span>Для оценки качества сверены пары пунктов и вердикты этой проверки с разметкой учебного комплекта.</span>
      </p>}
      <dl className="run-metrics" aria-label="Основные показатели">
        <div className="run-metric">
          <dt>Находки</dt>
          <dd><strong>{findings}</strong>
            <p>Карточки для разбора экспертом. В каждой есть исходные фрагменты.</p>
            <Link to={'/findings?run=' + encodeURIComponent(runId)}>Открыть список находок</Link>
          </dd>
        </div>
        {score && <>
          <RunScore title="Точность" matches={score.tp} total={score.tp + score.fp}
            basis={pdf ? ['выданной пары с отменой', 'выданных пар с отменой'] : ['выданной карточки', 'выданных карточек']} empty="Система не выдала пар для этой оценки."
            meaning="Доля верных среди выданных. Остальные — ложные тревоги."/>
          <RunScore title="Полнота" matches={score.tp} total={score.tp + score.fn}
            basis={pdf ? ['отмены по разметке', 'отмен по разметке'] : ['эталонной карточки', 'эталонных карточек']} empty="В разметке для этих файлов нет целевых пар."
            meaning="Доля найденных среди известных. Остальные система пропустила."/>
        </>}
      </dl>
      {!score && <p className="run-quality-unavailable">Для этих документов и даты проверки нет подходящей разметки. Точность и полнота неизвестны.</p>}
      {pdf && <BenchmarkPairs key={runId} report={pdf} showCounts={false}/>}
      <RunMetricSources runId={runId}/>
    </div>
  </section>
}
