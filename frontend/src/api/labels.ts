import type { Verdict } from './types'

export const VERDICT_LABELS: Record<Verdict, string> = {
  conflict: 'Противоречие',
  compatible: 'Не противоречие',
  version: 'Редакция',
  insufficient_data: 'Не хватает данных',
  anomaly: 'Ошибка в документе',
}
