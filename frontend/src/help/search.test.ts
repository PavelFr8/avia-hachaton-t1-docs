import { expect, it } from 'vitest'
import type { HelpTopic } from '../api/types'
import { searchTopics } from './search'

const topics: HelpTopic[] = [
  { topic_id: 'formats', question: 'Какие форматы документов поддерживаются?', answer: 'TXT, DOCX, PDF и XLSX.' },
  { topic_id: 'export_report', question: 'Как скачать отчёт?', answer: 'Отчёт доступен в форматах JSON, HTML и DOCX.' },
]

it('находит тему по общим словам без учёта регистра', () => {
  const result = searchTopics('СКАЧАТЬ отчёт', topics)
  expect(result.source).toBe('faq')
  expect(result.topic_ids).toEqual(['export_report'])
  expect(result.answer).toBe(topics[1].answer)
})

it('без совпадений отвечает none', () => {
  const result = searchTopics('погода завтра', topics)
  expect(result).toEqual({ answer: 'Не нашёл ответа. Переформулируйте вопрос или откройте раздел «Помощь».', source: 'none', topic_ids: [] })
})

it('короткие слова не считаются совпадением', () => {
  expect(searchTopics('и в на', topics).source).toBe('none')
})
