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
