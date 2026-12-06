import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import type { Document, Finding, RequirementGroup } from '../api/types'
import { api } from '../api/client'

type Props = { runId: string; documents: Record<string, Document>; findings: Finding[] }

const memberStatus = {
  source: 'Опорное требование', agrees: 'Согласуется', change: 'Требуется замена', review: 'Нужен эксперт',
}

function GroupCard({ runId, group, documents, findings }: Props & { group: RequirementGroup }) {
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
  const count = members.filter(m => m.status === 'change').length
  const plural = new Intl.PluralRules('ru').select(count)
  const noun = plural === 'one' ? 'замену' : plural === 'few' ? 'замены' : 'замен'
  const groupTitle = 'requirement-' + group.group_id
  return <section className="rv-requirement" aria-labelledby={groupTitle}>
    <h3 id={groupTitle}>{group.subject}</h3>
    <p>{group.reason}</p>
    <ol className="rv-group-members">{members.map(m => <li key={m.claim_id}>
      <div><strong>{m.file_name}</strong>
        <small>{m.span.clause_label} · {m.priority_level == null ? 'Уровень не указан' : 'Уровень ' + m.priority_level}</small>
      </div>
      <div><span className="rv-member-status">{group.accepted && m.status === 'change' ? 'Замена принята' : memberStatus[m.status]}</span>
        {m.status === 'change' && m.replace_from && m.replace_to
          ? <div className="rv-group-diff"><span className="rv-sr">Заменить </span><del>{m.replace_from}</del><span aria-hidden="true"> → </span><span className="rv-sr">на </span><ins>{m.replace_to}</ins></div>
          : <p>{m.value}</p>}
      </div>
    </li>)}</ol>
    <div className="rv-group-actions">
      {group.accepted ? <strong role="status">Замены приняты</strong>
        : group.actionable && count > 0 && <button className="rv-btn rv-primary" type="button" disabled={accept.isPending} onClick={() => accept.mutate()}>
          {accept.isPending ? 'Сохраняем…' : `Принять ${count} ${noun}`}
        </button>}
      <details>
        <summary>Пары документов ({group.finding_ids.length})</summary>
        {group.finding_ids.map(id => {
          const pair = findings.find(f => f.finding_id === id)
          const label = pair && [pair.claim_a, pair.claim_b].map(claim =>
            (members.find(m => m.doc_id === claim.doc_id)?.file_name ?? documents[claim.doc_id]?.file_name ?? claim.doc_id) + ' · ' + claim.span.clause_label).join(' и ')
          return <Link key={id} className="rv-link" to={'/findings?' + new URLSearchParams({ run: runId, view: 'groups', finding: id })}>{label || id}</Link>
        })}
      </details>
    </div>
    {accept.error && <p role="alert">Не удалось принять замены. {accept.error.message}</p>}
  </section>
}

export function RequirementGroups(props: Props) {
  const { runId } = props
  const groups = useQuery({ queryKey: ['requirement-groups', runId], queryFn: () => api.listRequirementGroups(runId), retry: false })
  return <section className="rv-groups" aria-label="По требованиям">
    <h2>По требованиям</h2>
    {groups.isLoading && <p role="status">Загружаем требования…</p>}
    {groups.error && <p role="alert">Не удалось загрузить группы. {groups.error.message} <button type="button" className="rv-link" onClick={() => groups.refetch()}>Повторить</button></p>}
    {groups.isSuccess && !groups.data?.length && <p>{groups.data === null
      ? 'Группы требований недоступны для этой проверки.' : 'Общих требований для группового разбора не найдено.'}</p>}
    {groups.data?.map(group => <GroupCard key={group.group_id} {...props} group={group}/>)}
    <Link className="rv-link" to={'/findings?' + new URLSearchParams({ run: runId, view: 'all' })}>Открыть пары</Link>
  </section>
}
