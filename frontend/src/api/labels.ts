import type { components } from './schema'
import type { Verdict } from './types'

type Schemas = components['schemas']

export const VERDICT_LABELS: Record<Verdict, string> = {
  conflict: 'Противоречие',
  compatible: 'Не противоречие',
  version: 'Редакция',
  insufficient_data: 'Не хватает данных',
  anomaly: 'Ошибка в документе',
}

export const SUBTYPE_LABELS: Record<Schemas['Subtype'], string> = {
  incompatible: 'требования несовместимы',
  limits_differ: 'разные пределы',
  modality_clash: 'обязательно против «допускается не»',
  definition_differs: 'разные определения термина',
  equal_after_conversion: 'равны после пересчёта единиц',
  disjoint_scope: 'разные условия применения',
  special_scope: 'частное требование в своей области',
  modality_compatible: 'модальности совместимы',
  edition_change: 'смена редакции',
  outdated_reference: 'ссылка на заменённую редакцию',
  unresolved_scope: 'условия применения не определены',
  incomparable_basis: 'несопоставимые основания',
  external_reference: 'нужен внешний документ',
  missing_metadata: 'нет метаданных документа',
  dimension_error: 'ошибка размерности',
}

export const TYPE_LABELS: Record<Schemas['ContradictionType'], string> = {
  numeric: 'Числовое значение',
  units: 'Единицы измерения',
  dates: 'Даты и сроки',
  terminology: 'Терминология',
  reference: 'Ссылки на редакции',
  modality: 'Логика требований',
}

export const SEVERITY_LABELS: Record<Schemas['Severity'], string> = {
  high: 'высокая',
  medium: 'средняя',
  low: 'низкая',
}

export const RULE_LABELS: Record<Schemas['RuleId'], string> = {
  active_edition: 'Действующая редакция на дату анализа',
  explicit_supersede: 'Явная замена документа',
  special_scope: 'Частное требование в своей области',
  hierarchy: 'Иерархия: норматив > стандарт > регламент',
  explicit_link: 'Явно указанная связь документов',
  expert: 'Правила не дают ответа — решение эксперта',
  newer_version: 'Более поздняя редакция (флаг конфигурации)',
}

/** Короткие названия правил для колонки таблицы. */
export const RULE_SHORT_LABELS: Record<Schemas['RuleId'], string> = {
  active_edition: 'Действующая редакция',
  explicit_supersede: 'Явная замена',
  special_scope: 'Частное требование',
  hierarchy: 'Иерархия',
  explicit_link: 'Явная связь',
  expert: 'Эксперт',
  newer_version: 'Более поздняя редакция',
}

export const RUN_STATUS_LABELS: Record<Schemas['RunStatus'], string> = {
  queued: 'в очереди',
  running: 'идёт анализ',
  done: 'готово',
  failed: 'ошибка',
}

export function analysisFailureText(error?: string | null): string {
  if (error?.includes('No such file or directory') && /(?:documents|findings)\.sample\.json/.test(error)) {
    return 'Документы загружены. На сервере подключена демонстрационная версия сравнения. Для анализа ваших файлов нужен рабочий модуль сравнения.'
  }
  return error ? `Ошибка анализа. ${error}` : 'Ошибка анализа.'
}

export const DECISION_LABELS: Record<Schemas['DecisionAction'], string> = {
  accept: 'Принято',
  reject: 'Отклонено',
  edit: 'Изменено',
}
