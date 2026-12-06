import type { Finding } from '../api/types'
import { chosenVariant } from './reviewPresentation'

const VARIANT_ICONS: Record<string, string> = { 'Новый вариант': '✎', 'Отклонено': '✕' }

export function FindingStatus({ finding }: { finding: Finding }) {
  const variant = chosenVariant(finding)
  const pending = finding.resolution.requires_expert ? 'Нужен эксперт'
    : finding.proposal ? 'Есть рекомендация' : 'Ожидает подтверждения'
  return <span className="rv-badge" data-expert={!variant && finding.resolution.requires_expert} data-action={finding.decision?.action}>
    {variant && <span aria-hidden="true">{VARIANT_ICONS[variant] ?? '✓'} </span>}
    {!variant && finding.resolution.requires_expert && <span aria-hidden="true">⚠ </span>}
    <span>{variant ?? pending}</span>
  </span>
}
