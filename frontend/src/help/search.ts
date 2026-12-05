// Поиск по справке в режиме моков: пересечение слов вопроса со словами темы.
import type { HelpAnswer, HelpTopic } from '../api/types'

const NOT_FOUND = 'Не нашёл ответа. Переформулируйте вопрос или откройте раздел «Помощь».'
const MIN_WORD = 3

function words(text: string): Set<string> {
  return new Set((text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).filter((word) => word.length >= MIN_WORD))
}

export function searchTopics(question: string, topics: HelpTopic[]): HelpAnswer {
  const asked = words(question)
  let best: HelpTopic | null = null
  let bestScore = 0
  for (const topic of topics) {
    const known = words(`${topic.question} ${topic.answer}`)
    const score = [...asked].filter((word) => known.has(word)).length
    if (score > bestScore) {
      best = topic
      bestScore = score
    }
  }
  if (!best) return { answer: NOT_FOUND, source: 'none', topic_ids: [] }
  return { answer: best.answer, source: 'faq', topic_ids: [best.topic_id] }
}
