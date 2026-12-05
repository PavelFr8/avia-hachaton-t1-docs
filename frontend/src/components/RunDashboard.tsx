import { useId, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, Label, LabelList, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { SEVERITY_LABELS } from '../api/labels'
import type { Count, PairCount, RunSummary } from '../findings/summary'
import '../styles/dashboard.css'

type Props = {
  summary: RunSummary
  typeUrl: (type: string) => string
  reviewHref: string
}

// Цвета заливок задаёт dashboard.css (переменные --db-*, собранные из tokens.css); в SVG они попадают через var().
const fillOf = (key: string) => `var(--db-${key})`

// В jsdom нет раскладки: со стартовым размером графики рисуются и в тестах, без предупреждений о размере 0×0.
const INITIAL_CHART_WIDTH = 300

const STATUS_LEGEND = [{ key: 'decided', label: 'Решено' }, { key: 'open', label: 'Открыто' }]

const tooltipStyle = { border: '1px solid var(--line)', borderRadius: 'var(--radius-sm)', fontSize: 14 }

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

function openFindingsText(count: number) {
  return `${count} ${new Intl.PluralRules('ru').select(count) === 'one' ? 'открытая' : 'открытых'}`
}

export function RunDashboard({ summary, typeUrl, reviewHref }: Props) {
  if (summary.total === 0) {
    return <div className="rv-empty db-empty">
      <h2>Расхождений не найдено</h2>
      <p>Правила не нашли расхождений между документами этой проверки.</p>
      <Link className="rv-btn" to="/documents">К документам</Link>
    </div>
  }
  const ratedTotal = summary.bySeverity.reduce((sum, count) => sum + count.total, 0)
  return <div className="db">
    <section className="db-overview" aria-label="Итоги проверки">
      <dl className="db-tiles">
        <Tile label="Всего находок" value={summary.total} note={`Пар документов: ${summary.pairs.length}`} />
        <Tile label="Требуют решения" value={summary.open} note="Ждут решения эксперта" mark="open" />
        <Tile label="Противоречия" value={summary.conflicts} note={`из них высокой критичности: ${summary.highConflicts}`} mark="conflict" />
        <Tile label="Не противоречие" value={summary.compatible} note="Ложные тревоги, отсеянные правилами" mark="compatible" />
      </dl>
      <div className="db-progress">
        <div className="db-progress-meter">
          <div className="db-progress-label">
            <span>Решено {summary.decided} из {summary.total}</span>
            <strong>{Math.round(summary.decided / summary.total * 100)}%</strong>
          </div>
          <progress className="rv-progress" value={summary.decided} max={summary.total} aria-hidden="true" />
        </div>
        <Link className="rv-btn rv-primary" to={reviewHref}>
          {summary.open ? `Разобрать все · ${openFindingsText(summary.open)}` : 'Открыть разбор'}&nbsp; ›
        </Link>
      </div>
    </section>

    <div className="db-charts">
      <ChartPanel title="Находки по типам" legend={STATUS_LEGEND}>
        <StatusBars title="Находки по типам" counts={summary.byType} />
      </ChartPanel>
      <ChartPanel title="Вердикты">
        <VerdictRing counts={summary.byVerdict} total={summary.total} />
      </ChartPanel>
      {summary.bySeverity.length > 0 &&
        <ChartPanel title="Критичность" note={`Оценено находок: ${ratedTotal} из ${summary.total}`} legend={STATUS_LEGEND}>
          <StatusBars title="Критичность" counts={summary.bySeverity} />
        </ChartPanel>}
    </div>

    <DiscrepancyTypes counts={summary.byType} open={summary.open} typeUrl={typeUrl} />

    <section className="db-section" aria-labelledby="db-pairs-title">
      <h2 id="db-pairs-title">Пары документов</h2>
      <PairMatrix pairs={summary.pairs} />
    </section>

  </div>
}

function Tile({ label, value, note, mark }: { label: string; value: number; note: string; mark?: string }) {
  return <div className="db-tile" data-mark={mark}>
    <dt>{label}</dt>
    <dd className="db-tile-value">{value}</dd>
    <dd className="db-tile-note">{note}</dd>
  </div>
}

type LegendItem = { key: string; label: string; value?: number }

function Legend({ items }: { items: LegendItem[] }) {
  return <ul className="db-legend">
    {items.map(item => <li key={item.key}>
      <i style={{ background: fillOf(item.key) }} aria-hidden="true" />
      <span>{item.label}</span>
      {item.value !== undefined && <strong>{item.value}</strong>}
    </li>)}
  </ul>
}

type ChartPanelProps = { title: string; note?: string; legend?: LegendItem[]; children: ReactNode }

function ChartPanel({ title, note, legend, children }: ChartPanelProps) {
  return <figure className="db-panel">
    <figcaption>
      <h2>{title}</h2>
      {note && <p>{note}</p>}
      {legend && <Legend items={legend} />}
    </figcaption>
    {children}
  </figure>
}

type StatusRow = { label: string; total: number; open: number; decided: number }

// Пустой сегмент recharts не рисует вместе с его подписью: если открытых нет, итог подписывает сегмент «Решено».
const totalWhenAllDecided = (entry: { payload: StatusRow }) => entry.payload.open === 0 ? entry.payload.total : null

function StatusBars({ title, counts }: { title: string; counts: Count[] }) {
  const rows: StatusRow[] = counts.map(count => ({ label: capitalize(count.label), total: count.total, open: count.open, decided: count.total - count.open }))
  const height = rows.length * 40 + 8
  const description = `${title}: ` + rows.map(row => `${row.label} — ${row.total}, открыто ${row.open}`).join('; ')
  return <ResponsiveContainer width="100%" height={height} initialDimension={{ width: INITIAL_CHART_WIDTH, height }}
    role="img" aria-label={description}>
    <BarChart data={rows} layout="vertical" barSize={20} margin={{ top: 4, right: 36, bottom: 4, left: 0 }} accessibilityLayer={false}>
      <XAxis type="number" hide allowDecimals={false} domain={[0, 'dataMax']} />
      <YAxis type="category" dataKey="label" width="auto" tickLine={false} axisLine={false} tick={{ fill: 'var(--ink)', fontSize: 14 }} />
      <Tooltip cursor={{ fill: 'var(--ice)' }} contentStyle={tooltipStyle} />
      <Bar dataKey="decided" name="Решено" stackId="status" fill={fillOf('decided')} stroke="var(--surface)" strokeWidth={2}>
        <LabelList valueAccessor={totalWhenAllDecided} position="right" fill="var(--ink)" fontSize={14} />
      </Bar>
      <Bar dataKey="open" name="Открыто" stackId="status" fill={fillOf('open')} stroke="var(--surface)" strokeWidth={2} radius={[0, 4, 4, 0]}>
        <LabelList dataKey="total" position="right" fill="var(--ink)" fontSize={14} />
      </Bar>
    </BarChart>
  </ResponsiveContainer>
}

function VerdictRing({ counts, total }: { counts: Count[]; total: number }) {
  const sectors = counts.map(count => ({ ...count, fill: fillOf(count.key) }))
  const description = 'Вердикты: ' + counts.map(count => `${count.label} — ${count.total}`).join('; ')
  return <div className="db-ring">
    <ResponsiveContainer width="100%" height={168} initialDimension={{ width: 168, height: 168 }} role="img" aria-label={description}>
      <PieChart accessibilityLayer={false}>
        <Pie data={sectors} dataKey="total" nameKey="label" innerRadius="62%" outerRadius="96%" stroke="var(--surface)" strokeWidth={2} rootTabIndex={-1}>
          <Label value={total} position="center" fill="var(--ink)" fontSize={28} fontWeight={500} />
        </Pie>
        <Tooltip contentStyle={tooltipStyle} />
      </PieChart>
    </ResponsiveContainer>
    <Legend items={counts.map(count => ({ key: count.key, label: count.label, value: count.total }))} />
  </div>
}

const typeLabel = (count: Count) => count.key === 'numeric' ? 'Числовые значения' : count.label

const typeIconPaths: Record<string, string> = {
  units: 'M3 8h18v8H3z M7 8v4m5-4v3m5-3v4',
  dates: 'M4 6h16v15H4z M4 10h16M8 3v5m8-5v5m-8 7h3m2 0h3',
  terminology: 'M4 5h6c1 0 2 1 2 2 0-1 1-2 2-2h6v14h-6c-1 0-2 1-2 2 0-1-1-2-2-2H4z M12 7v14',
  reference: 'M10 13l4-4m-5 7-2 2a3.5 3.5 0 0 1-5-5l4-4a3.5 3.5 0 0 1 5 0m2 6a3.5 3.5 0 0 0 5 0l4-4a3.5 3.5 0 0 0-5-5l-2 2',
  modality: 'M9 3h6v5H9z M3 16h6v5H3zm12 0h6v5h-6z M12 8v4m-6 4v-4h12v4',
}

function DiscrepancyTypes({ counts, open, typeUrl }: { counts: Count[]; open: number; typeUrl: Props['typeUrl'] }) {
  const [selectedKey, setSelectedKey] = useState<string>()
  const cardId = useId()
  const selected = counts.find(count => count.key === selectedKey) ?? counts[0]
  if (!selected) return null

  return <section className="db-types" aria-labelledby="db-types-title">
    <header className="db-types-header">
      <h2 id="db-types-title">Типы расхождений</h2>
      <span className="db-types-status">
        {open === 0 && <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
          <path d="m3 12 6 6L21 6" />
        </svg>}
        {open ? `Открыто ${open}` : 'Открытых нет'}
      </span>
    </header>
    <div className="db-type-options" role="group" aria-label="Категории расхождений">
      {counts.map(count => <button key={count.key} type="button" className="db-type-option"
        aria-pressed={count.key === selected.key} aria-controls={cardId} onClick={() => setSelectedKey(count.key)}>
        <span>{typeLabel(count)}</span> <strong>{count.total}</strong>
      </button>)}
    </div>
    <article className="db-type-detail" id={cardId} aria-labelledby={`${cardId}-title`}>
      <h3 id={`${cardId}-title`}>
        {selected.key === 'numeric'
          ? <span className="db-type-icon db-type-numerals" aria-hidden="true">123</span>
          : <svg className="db-type-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d={typeIconPaths[selected.key]} />
          </svg>}
        {typeLabel(selected)}
      </h3>
      <div className="db-type-body">
        <dl className="db-type-metrics">
          <div><dt>Найдено</dt><dd>{selected.total}</dd></div>
          <div><dt>Открыто</dt><dd>{selected.open}</dd></div>
          <div className="db-type-severity">
            <dt>Макс. критичность</dt>
            <dd data-level={selected.highest}>{selected.highest ? capitalize(SEVERITY_LABELS[selected.highest]) : 'Не задана'}</dd>
          </div>
        </dl>
        <Link className="db-type-link" to={typeUrl(selected.key)}>
          Посмотреть замечания
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M3 12h17m-7-7 7 7-7 7" />
          </svg>
        </Link>
      </div>
    </article>
  </section>
}

function PairMatrix({ pairs }: { pairs: PairCount[] }) {
  const names = [...new Set(pairs.flatMap(pair => [pair.a, pair.b]))].sort()
  const totals = new Map(pairs.map(pair => [`${pair.a}\n${pair.b}`, pair.total]))
  const largest = Math.max(...pairs.map(pair => pair.total))
  // Каждая пара — одна ячейка нижнего треугольника. Диагональ (находки внутри одного документа) — только если такие есть.
  const withDiagonal = pairs.some(pair => pair.a === pair.b)
  const rows = withDiagonal ? names : names.slice(1)
  const columns = withDiagonal ? names : names.slice(0, -1)
  return <div className="db-matrix-wrap">
    <table className="db-matrix">
      <caption className="rv-sr">Находки по парам документов</caption>
      <thead><tr><td />{columns.map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
      <tbody>{rows.map((row, rowIndex) => <tr key={row}>
        <th scope="row">{row}</th>
        {columns.map((column, columnIndex) => {
          if (columnIndex > rowIndex) return <td key={column} className="db-matrix-void" />
          const total = totals.get(`${column}\n${row}`) ?? 0
          return <td key={column} data-empty={total === 0} style={{ '--db-heat': total / largest } as CSSProperties}>{total}</td>
        })}
      </tr>)}</tbody>
    </table>
  </div>
}
