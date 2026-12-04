import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'

export function DocumentsPage() {
  const queryClient = useQueryClient()
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const upload = useMutation({
    mutationFn: api.uploadDocuments,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['documents'] }),
  })
  const analyze = useMutation({
    mutationFn: () => api.startAnalysis({ llm_mode: 'online' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['analyses'] }),
  })
  return (
    <section>
      <h1>Документы</h1>
      <input
        type="file"
        multiple
        accept=".txt,.docx,.pdf,.xlsx"
        onChange={(event) => upload.mutate(Array.from(event.target.files ?? []))}
      />
      <button type="button" onClick={() => analyze.mutate()}>
        Запустить анализ
      </button>
      {upload.error && <p role="alert">{upload.error.message}</p>}
      <ul>
        {(documents.data ?? []).map((document) => (
          <li key={document.doc_id}>
            {document.doc_id} · {document.designation ?? document.file_name} · {document.doc_type ?? '—'}
            {' · уровень '}
            {document.priority_level ?? '—'}
          </li>
        ))}
      </ul>
    </section>
  )
}
