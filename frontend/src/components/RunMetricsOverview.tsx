import { Link } from 'react-router-dom'
import type { AdminMetrics } from '../api/types'
import { BenchmarkPairs } from './QualityBenchmarks'
import { RunMetricSources } from './RunMetricSources'
import './RunMetricsOverview.css'

const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 2 })
const plural = new Intl.PluralRules('ru-RU')

type Nouns = [string, string]
const scoreBasis: Record<'original_pdf' | 'organizer_pack' | 'synthetic', { issued: Nouns; expected: Nouns }> = {
  original_pdf: { issued: ['выданной пары с отменой', 'выданных пар с отменой'], expected: ['отмены по разметке', 'отмен по разметке'] },
  organizer_pack: { issued: ['выданной карточки конфликта', 'выданных карточек конфликта'], expected: ['расхождения по разметке', 'расхождений по разметке'] },
  synthetic: { issued: ['выданной карточки', 'выданных карточек'], expected: ['эталонной карточки', 'эталонных карточек'] },
}

function RunScore({ title, matches, total, basis, empty, meaning }: {
  title: string; matches: number; total: number; basis: Nouns; empty: string; meaning: string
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
  const benchmark = metrics.run_benchmark
  const synthetic = metrics.run_quality
  const score = benchmark ?? synthetic?.overall
  const basis = scoreBasis[benchmark?.source_kind ?? 'synthetic']
  const findings = Object.values(metrics.pipeline.findings_by_verdict).reduce((sum, n) => sum + n, 0)
  return <section className="corpus-ui-panel corpus-dashboard-panel" aria-labelledby="overview">
    <div className="corpus-ui-panel-head"><h2 id="overview">Показатели проверки</h2></div>
    <div className="corpus-dashboard-body run-overview">
      {benchmark && <p className="run-score-scope"><strong>{benchmark.title}</strong>
        {benchmark.source_kind === 'original_pdf'
          ? <span>В проверке {benchmark.documents} PDF. Команда отметила, какая директива отменяет какую. С этими парами сверяем находки.</span>
          : <span>Файлов из учебного комплекта организатора — {benchmark.documents}. Сверяем пункты, значения и единицы измерения в карточках этой проверки. Разметку составила команда.</span>}
      </p>}
      {!benchmark && synthetic && <p className="run-score-scope"><strong>Учебный комплект {synthetic.dataset}</strong>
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
            basis={basis.issued} empty="Система не выдала пар для этой оценки."
            meaning="Доля верных среди выданных. Остальные — ложные тревоги."/>
          <RunScore title="Полнота" matches={score.tp} total={score.tp + score.fn}
            basis={basis.expected} empty="В разметке для этих файлов нет целевых пар."
            meaning="Доля найденных среди известных. Остальные система пропустила."/>
        </>}
      </dl>
      {!score && <p className="run-quality-unavailable">Для этих документов и даты проверки нет подходящей разметки. Точность и полнота неизвестны.</p>}
      {benchmark && <BenchmarkPairs key={runId} report={benchmark} runId={runId} showCounts={false}/>}
      <RunMetricSources runId={runId}/>
    </div>
  </section>
}
