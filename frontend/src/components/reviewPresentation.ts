import { SUBTYPE_LABELS } from '../api/labels'
import type { Claim, Finding } from '../api/types'

export function findingSubject(finding: Finding) {
  const claim = finding.claim_a
  const label = claim.attribute || claim.term || claim.action || SUBTYPE_LABELS[finding.subtype]
  return label.charAt(0).toUpperCase() + label.slice(1)
}

export function evidenceValue(claim: Claim) {
  return claim.value?.raw || claim.modality?.raw || claim.references[0]?.raw || undefined
}

/** Утверждение, которое выбрано по правилу унификации; у ручного разбора его нет. */
export function preferredClaim(finding: Finding) {
  const { resolution, claim_a, claim_b } = finding
  if (resolution.requires_expert) return undefined
  return [claim_a, claim_b].find(claim => resolution.winner_claim_id
    ? resolution.winner_claim_id === claim.claim_id : claim_a.doc_id !== claim_b.doc_id && resolution.winner_doc_id === claim.doc_id)
}

/** Текст решения, когда эксперт выбрал формулировку одного из источников. */
export function sourceChoiceText(fileName: string, claim: Claim) {
  return `Принять формулировку из ${fileName}, ${claim.span.clause_label}: «${claim.span.quote}».`
}

const SOURCE_NAMES = ['Первый источник', 'Второй источник']

/** Какой вариант выбрал эксперт: один из источников, свой текст или отказ. */
export function chosenVariant(finding: Finding): string | undefined {
  const decision = finding.decision
  if (!decision) return undefined
  if (decision.action === 'reject') return 'Отклонено'
  const sources = [finding.claim_a, finding.claim_b]
  if (decision.action === 'accept') {
    const winner = preferredClaim(finding)
    return winner ? SOURCE_NAMES[sources.indexOf(winner)] : 'Принято'
  }
  const finalText = decision.final_text ?? ''
  const pickedIndex = sources.findIndex(claim => finalText.startsWith('Принять формулировку из ')
    && finalText.endsWith(`, ${claim.span.clause_label}: «${claim.span.quote}».`))
  return pickedIndex >= 0 ? SOURCE_NAMES[pickedIndex] : 'Новый вариант'
}
