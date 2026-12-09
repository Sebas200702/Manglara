import { READ_ACTIONS, READ_MAX_ITEMS, READ_MAX_TEXT, READ_MAX_TOTAL, type ReadAction, type ReadParagraph } from './academic-embed-types'

const isRecord = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === 'object'

/** Devuelve la carga de `academic:read` o null si rompe el contrato v1 (el mensaje se descarta). */
export const parseRead = (data: Record<string, unknown>): { paragraphs: ReadParagraph[]; start: number } | null => {
  const { paragraphs, start } = data
  if (!Array.isArray(paragraphs) || paragraphs.length < 1 || paragraphs.length > READ_MAX_ITEMS) return null
  if (!Number.isInteger(start) || (start as number) < 0 || (start as number) >= paragraphs.length) return null
  let total = 0
  const parsed: ReadParagraph[] = []
  for (const item of paragraphs) {
    if (!isRecord(item) || !Number.isInteger(item.id) || typeof item.text !== 'string') return null
    if (item.text.length < 1 || item.text.length > READ_MAX_TEXT) return null
    total += item.text.length
    if (total > READ_MAX_TOTAL) return null
    parsed.push({ id: item.id as number, text: item.text })
  }
  return { paragraphs: parsed, start: start as number }
}

export const parseReadAction = (data: Record<string, unknown>): ReadAction | null =>
  typeof data.action === 'string' && READ_ACTIONS.includes(data.action) ? (data.action as ReadAction) : null
