import type { Finding } from '../api/types'
import { chosenVariant } from './reviewPresentation'

const VARIANT_ICONS: Record<string, string> = { 'Новый вариант': '✎', 'Отклонено': '✕' }

/** Статус находки: какой вариант выбрал эксперт, или «Требует решения». */
export function FindingStatus({ finding }: { finding: Finding }) {
  const variant = chosenVariant(finding)
  return <span className="rv-badge" data-done={Boolean(variant)} data-action={finding.decision?.action}>
    <span aria-hidden="true">{variant ? VARIANT_ICONS[variant] ?? '✓' : '⚠'}</span> <span>{variant ?? 'Требует решения'}</span>
  </span>
}
