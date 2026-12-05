import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { RULE_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { components } from '../api/schema'
import type { AdminMetrics } from '../api/types'
import './WorkspacePages.css'

type Schemas = components['schemas']
type QualityReport = Schemas['QualityReport']
type TypeQuality = Schemas['TypeQuality']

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

function ratio(value: number | null | undefined): string {
  if (value == null) return '—'
  return value.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function count(value: number | null | undefined): string {
  return value == null ? '—' : value.toLocaleString('ru-RU')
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

function Tiles({ items }: { items: [string, string, boolean?][] }) {
  return (
    <dl className="tiles">
      {items.map(([label, value, warn]) => (
        <div key={label} className={warn ? 'tile tile--warn' : 'tile'}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function QualityRow({ label, quality }: { label: string; quality: TypeQuality }) {
  const warn = belowThreshold(quality.precision) || belowThreshold(quality.recall)
  return (
    <tr className={warn ? 'row--warn' : undefined}>
      <td>{label}</td>
      <td>{quality.tp}</td>
      <td>{quality.fp}</td>
      <td>{quality.fn}</td>
      <td>{ratio(quality.precision)}</td>
      <td>{ratio(quality.recall)}</td>
      <td>{ratio(quality.f1)}</td>
    </tr>
  )
}

function QualitySection({ report }: { report: QualityReport }) {
  const { overall } = report
  const invariance =
    report.verdict_invariance == null ? 'не проверялось' : report.verdict_invariance ? 'совпадают' : 'расходятся'
  return (
    <Section id={`quality-${report.dataset}`} title={`Качество на ${report.dataset}`}>
      <p className="muted">
        Оценка {new Date(report.evaluated_at).toLocaleString('ru-RU')}
        {report.commit && <>, коммит <span className="mono">{report.commit}</span></>}. Приёмка: precision и
        recall не ниже, чем порог 0,8.
      </p>
      <Tiles
        items={[
          ['Precision', ratio(overall.precision), belowThreshold(overall.precision)],
          ['Recall', ratio(overall.recall), belowThreshold(overall.recall)],
          ['F1', ratio(overall.f1)],
          ['Точность цитат', ratio(report.citation_exactness), report.citation_exactness !== 1],
          ['Вердикт «не противоречие»', ratio(report.compatible_accuracy)],
          ['Вердикт «редакция»', ratio(report.version_accuracy)],
          ['Вердикты с LLM и без', invariance, report.verdict_invariance === false],
        ]}
      />
      <div className="corpus-dashboard-scroll"><table className="metrics__table">
        <caption className="muted">По типам; строки ниже порога 0,8 выделены</caption>
        <thead>
          <tr>
            <th>Тип</th>
            <th>TP</th>
            <th>FP</th>
            <th>FN</th>
            <th>P</th>
            <th>R</th>
            <th>F1</th>
          </tr>
        </thead>
        <tbody>
          {report.per_type.map((quality) => (
            <QualityRow key={quality.type} label={quality.type ? TYPE_LABELS[quality.type] : '—'} quality={quality} />
          ))}
          <QualityRow label="Всего" quality={overall} />
        </tbody>
      </table></div>
    </Section>
  )
}

function Breakdown<K extends string>({ title, values, labels }: {
  title: string
  values: Record<string, number>
  labels: Record<K, string>
}) {
  const entries = Object.entries(values).filter(([, value]) => value > 0)
  return (
    <div className="breakdown">
      <h3>{title}</h3>
      {entries.length === 0 ? (
        <p className="muted">—</p>
      ) : (
        <ul>
          {entries.map(([key, value]) => (
            <li key={key}>
              <span>{labels[key as K] ?? key}</span>
              <b>{value}</b>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function PipelineSection({ pipeline }: { pipeline: AdminMetrics['pipeline'] }) {
  const lastRun = pipeline.last_run
  return (
    <Section id="pipeline" title="Конвейер">
      <Tiles
        items={[
          ['Запусков всего', count(pipeline.runs_total)],
          ['Покрытие извлечения', ratio(pipeline.extraction_coverage)],
          ['Доля вердиктов по правилам', ratio(pipeline.rule_share)],
          ['Доля утверждений через LLM', ratio(pipeline.llm_assist_share)],
        ]}
      />
      {lastRun && (
        <>
          <h3>Последний запуск</h3>
          <Tiles
            items={(Object.keys(RUN_COUNT_LABELS) as (keyof typeof RUN_COUNT_LABELS)[]).map((key) => [
              RUN_COUNT_LABELS[key],
              count(lastRun[key]),
            ])}
          />
        </>
      )}
      <div className="breakdowns">
        <Breakdown title="По вердиктам" values={pipeline.findings_by_verdict} labels={VERDICT_LABELS} />
        <Breakdown title="По типам" values={pipeline.findings_by_type} labels={TYPE_LABELS} />
        <Breakdown title="По критичности" values={pipeline.findings_by_severity} labels={SEVERITY_LABELS} />
      </div>
      {pipeline.stage_timings.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table">
          <caption className="muted">Время этапов, мс</caption>
          <thead>
            <tr>
              <th>Этап</th>
              <th>Последний</th>
              <th>p50</th>
              <th>p95</th>
            </tr>
          </thead>
          <tbody>
            {pipeline.stage_timings.map((timing) => (
              <tr key={timing.stage}>
                <td>{STAGE_LABELS[timing.stage]}</td>
                <td>{count(timing.last_ms)}</td>
                <td>{count(timing.p50_ms)}</td>
                <td>{count(timing.p95_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Section>
  )
}

function LlmSection({ llm }: { llm: AdminMetrics['llm'] }) {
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
          ['Токены на вход / выход', `${count(llm.tokens_in)} / ${count(llm.tokens_out)}`],
          ['Задержка p50 / p95, мс', `${count(llm.latency_ms_p50)} / ${count(llm.latency_ms_p95)}`],
          ['Ответы по схеме', ratio(llm.schema_valid_rate)],
          ['Отклонено проверкой кода', count(llm.rejected_by_verifier)],
        ]}
      />
      {llm.by_task.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table">
          <thead>
            <tr>
              <th>Задача</th>
              <th>Вызовы</th>
              <th>Ошибки</th>
              <th>Из кэша</th>
            </tr>
          </thead>
          <tbody>
            {llm.by_task.map((task) => (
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

function DecisionsSection({ decisions }: { decisions: AdminMetrics['decisions'] }) {
  const rules = decisions.by_rule.filter((rule) => rule.accepted + rule.rejected + rule.edited > 0)
  return (
    <Section id="decisions" title="Решения эксперта">
      <Tiles
        items={[
          ['Принято', count(decisions.accepted)],
          ['Отклонено', count(decisions.rejected)],
          ['Изменено', count(decisions.edited)],
        ]}
      />
      {rules.length > 0 && (
        <div className="corpus-dashboard-scroll"><table className="metrics__table">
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
        <Link to="/journal">Открыть журнал решений</Link>
      </p>
    </Section>
  )
}

export function AdminPage() {
  const metrics = useQuery({ queryKey: ['admin-metrics'], queryFn: api.getAdminMetrics })

  return (
    <section className="corpus-ui-page corpus-ui-metrics">
      <Link to="/history" className="corpus-ui-back">Мои проверки</Link>
      <header className="corpus-ui-heading">
        <h1>Метрики</h1>
        {metrics.data?.run_id && (
          <Link className="corpus-ui-btn corpus-ui-secondary" to={'/findings?run=' + encodeURIComponent(metrics.data.run_id)}>
            Открыть результаты {metrics.data.run_id}
          </Link>
        )}
      </header>
      {metrics.isPending && <p role="status">Загружаем метрики…</p>}
      {metrics.error && <div className="corpus-ui-feedback" role="alert">
        <p>Не удалось загрузить метрики. {metrics.error.message}</p>
        <button className="corpus-ui-link" type="button" onClick={() => metrics.refetch()}>Повторить</button>
      </div>}
      {metrics.data && (
        <>
          {metrics.data.quality.length === 0 ? (
            <Section id="quality" title="Качество на размеченных данных">
              <p>Оценка на размеченных данных ещё не выполнена.</p>
              <p className="muted">Запустите <code>make eval</code> для проверки set_A и set_B.</p>
            </Section>
          ) : metrics.data.quality.map(report => <QualitySection key={report.dataset} report={report} />)}
          <PipelineSection pipeline={metrics.data.pipeline} />
          <LlmSection llm={metrics.data.llm} />
          <DecisionsSection decisions={metrics.data.decisions} />
        </>
      )}
    </section>
  )
}
