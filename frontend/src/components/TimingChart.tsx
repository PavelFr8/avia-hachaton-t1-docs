import timings from '../../../eval/checkpoint/txt-timings.json'

const milliseconds = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const maxTime = Math.max(...timings.summary.map(row => row.total_range_ms[1]))
const tickStep = Math.ceil(maxTime / 40) * 10
const scaleEnd = tickStep * 4
const position = (ms: number) => `${100 * ms / scaleEnd}%`

export function TimingChart() {
  return <>
    <p className="quality-metadata">
      <span>{timings.runs.length} замеров</span>
      <span><time dateTime={timings.analysis_date}>{new Date(timings.analysis_date).toLocaleDateString('ru-RU', { timeZone: 'UTC' })}</time></span>
      <span>Версия <code>{timings.revision}</code></span>
      <span>{timings.llm_mode === 'off' ? 'Без LLM' : `Режим LLM · ${timings.llm_mode}`}</span>
    </p>
    <figure className="timing-chart">
      <figcaption>Время от загрузки файлов до получения результатов, мс</figcaption>
      <div className="timing-head" aria-hidden="true">
        <span>Файлы</span>
        <div className="timing-axis">{[0, 1, 2, 3, 4].map(tick => <span key={tick} style={{ left: position(tick * tickStep) }}>{tick * tickStep}</span>)}</div>
        <span>Медиана</span>
      </div>
      <dl className="timing-rows">
        {timings.summary.map(row => {
          const [min, max] = row.total_range_ms
          return <div key={row.files} className="timing-row">
            <dt aria-label={`Файлов ${row.files}`}>{row.files}</dt>
            <dd>
              <div className="timing-track" aria-hidden="true">
                <i className="timing-range" style={{ left: position(min), width: position(max - min) }}/>
                <i className="timing-median" style={{ left: position(row.total_ms) }}/>
              </div>
              <strong aria-label={`Медиана ${milliseconds.format(row.total_ms)} мс`}>{milliseconds.format(row.total_ms)} мс</strong>
              <small aria-label={`Диапазон от ${milliseconds.format(min)} до ${milliseconds.format(max)} мс`}>{milliseconds.format(min)}–{milliseconds.format(max)} мс</small>
            </dd>
          </div>
        })}
      </dl>
      <p className="timing-legend"><span>Диапазон замеров</span><span>Медиана</span></p>
    </figure>
    <details className="quality-details">
      <summary>Условия замера</summary>
      <p className="quality-scope">{timings.machine}. Python {timings.python}, FastAPI TestClient. Для каждого размера брали первые файлы из одного списка синтетических TXT.
        После одного прогрева измеряли каждый размер семь раз в перемешанном порядке. Каждый запуск начинался с пустой базы и кэша.
        Время включает загрузку, анализ и чтение ответа внутри процесса. Сеть, браузер и экспорт в замер не входят.</p>
    </details>
  </>
}
