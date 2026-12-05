import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import type { Decision, Document, Finding, RequirementGroup } from '../api/types'
import { api } from '../api/client'
import { DECISION_LABELS } from '../api/labels'

type Props = { runId: string; documents: Record<string, Document>; findings: Finding[] }

const memberStatus = {
  source: 'Опорное требование', agrees: 'Согласуется', change: 'Требуется замена', review: 'Нужен эксперт',
}

type Member = RequirementGroup['members'][number]
type GroupCardProps = Pick<Props, 'runId' | 'documents'> & { group: RequirementGroup; findings: ReadonlyMap<string, Finding> }

function MemberRow({ member, decision, accepted }: { member: Member; decision?: Decision | null; accepted: boolean }) {
  const action = decision?.action ?? (accepted && member.status === 'change' ? 'accept' : undefined)
  let label = memberStatus[member.status]
  if (action) label = action === 'accept' && member.status === 'change' ? 'Замена принята' : DECISION_LABELS[action]
  const showDiff = member.status === 'change' && member.replace_from && member.replace_to && action !== 'edit' && action !== 'reject'
  return <li>
    <div><strong>{member.file_name}</strong>
      <small>{member.span.clause_label} · {member.priority_level == null ? 'Уровень не указан' : 'Уровень ' + member.priority_level}</small>
    </div>
    <div><span className="rv-member-status">{label}</span>
      {showDiff
        ? <div className="rv-group-diff"><span className="rv-sr">Заменить </span><del>{member.replace_from}</del><span aria-hidden="true"> → </span><span className="rv-sr">на </span><ins>{member.replace_to}</ins></div>
        : <p>{action === 'edit' ? decision?.final_text : member.value}</p>}
    </div>
  </li>
}

function GroupCard({ runId, group, documents, findings }: GroupCardProps) {
  const cache = useQueryClient()
  const groupsKey = ['requirement-groups', runId]
  const accept = useMutation({
    mutationFn: () => api.acceptRequirementGroup(runId, group.group_id),
    onSuccess: updated => {
      cache.setQueryData<RequirementGroup[]>(groupsKey, rows => rows?.map(row => row.group_id === updated.group_id ? updated : row))
    },
    onSettled: async () => {
      await Promise.all([groupsKey, ['findings', runId], ['decisions'], ['admin-metrics']].map(queryKey => cache.invalidateQueries({ queryKey })))
    },
  })
  const members = [...group.members].sort((a, b) => (a.priority_level ?? Infinity) - (b.priority_level ?? Infinity))
  const count = members.filter(m => m.status === 'change' && m.finding_id && !findings.get(m.finding_id)?.decision).length
  const hasOverride = group.finding_ids.some(id => {
    const decision = findings.get(id)?.decision
    return decision && decision.action !== 'accept'
  })
  const accepted = group.accepted && !hasOverride
  const plural = new Intl.PluralRules('ru').select(count)
  const noun = plural === 'one' ? 'замену' : plural === 'few' ? 'замены' : 'замен'
  const groupTitle = 'requirement-' + group.group_id
  return <section className="rv-requirement" aria-labelledby={groupTitle}>
    <h3 id={groupTitle}>{group.subject}</h3>
    <p>{group.reason}</p>
    <ol className="rv-group-members">{members.map(m => <MemberRow key={m.claim_id} member={m} accepted={accepted}
      decision={m.finding_id ? findings.get(m.finding_id)?.decision : undefined}/>)}</ol>
    <div className="rv-group-actions">
      {accepted ? <strong role="status">Замены приняты</strong>
        : group.actionable && !hasOverride && count > 0 && <button className="rv-btn rv-primary" type="button" disabled={accept.isPending} onClick={() => accept.mutate()}>
          {accept.isPending ? 'Сохраняем…' : `Принять ${count} ${noun}`}
        </button>}
      <details>
        <summary>Пары документов ({group.finding_ids.length})</summary>
        {group.finding_ids.map(id => {
          const pair = findings.get(id)
          const pairDecision = members.some(m => m.finding_id === id) ? undefined : pair?.decision
          const label = pair && [pair.claim_a, pair.claim_b].map(claim =>
            (members.find(m => m.doc_id === claim.doc_id)?.file_name ?? documents[claim.doc_id]?.file_name ?? claim.doc_id) + ' · ' + claim.span.clause_label).join(' и ')
          return <div key={id}>
            <Link className="rv-link" to={'/findings?' + new URLSearchParams({ run: runId, view: 'groups', finding: id })}>{label || id}</Link>
            {pairDecision && <><span className="rv-member-status">{DECISION_LABELS[pairDecision.action]}</span>
              {pairDecision.action === 'edit' && <p>{pairDecision.final_text}</p>}</>}
          </div>
        })}
      </details>
    </div>
    {accept.error && <p role="alert">Не удалось принять замены. {accept.error.message}</p>}
  </section>
}

export function RequirementGroups(props: Props) {
  const { runId } = props
  const findings = new Map(props.findings.map(f => [f.finding_id, f]))
  const groups = useQuery({ queryKey: ['requirement-groups', runId], queryFn: () => api.listRequirementGroups(runId), retry: false })
  return <section className="rv-groups" aria-label="По требованиям">
    <h2>По требованиям</h2>
    {groups.isLoading && <p role="status">Загружаем требования…</p>}
    {groups.error && <p role="alert">Не удалось загрузить группы. {groups.error.message} <button type="button" className="rv-link" onClick={() => groups.refetch()}>Повторить</button></p>}
    {groups.isSuccess && !groups.data?.length && <p>{groups.data === null
      ? 'Группы требований недоступны для этой проверки.' : 'Общих требований для группового разбора не найдено.'}</p>}
    {groups.data?.map(group => <GroupCard key={group.group_id} runId={runId} documents={props.documents} findings={findings} group={group}/>)}
    <Link className="rv-link" to={'/findings?' + new URLSearchParams({ run: runId, view: 'all' })}>Открыть пары</Link>
  </section>
}
