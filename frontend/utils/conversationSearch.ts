/**
 * Client-side search over conversation titles and message text. Pure (runs under node --test).
 */

export interface SearchableConversation {
  title: string
  messages: Array<{ content: string; kind?: string }>
}

export interface SearchHit<T> {
  conversation: T
  /** Text around the first match in a message body; empty when only the title matched. */
  snippet: string
}

const SNIPPET_RADIUS = 30

const makeSnippet = (text: string, index: number, length: number): string => {
  const start = Math.max(0, index - SNIPPET_RADIUS)
  const end = Math.min(text.length, index + length + SNIPPET_RADIUS)
  const body = text.slice(start, end).replace(/\s+/g, ' ').trim()
  return `${start > 0 ? '…' : ''}${body}${end < text.length ? '…' : ''}`
}

/** Case-insensitive substring match. An empty or whitespace-only query returns []. */
export function searchConversations<T extends SearchableConversation>(
  items: T[],
  query: string
): SearchHit<T>[] {
  const q = query.trim().toLowerCase()
  if (!q) return []
  const hits: SearchHit<T>[] = []
  for (const conversation of items) {
    let snippet = ''
    let matched = (conversation.title ?? '').toLowerCase().includes(q)
    for (const message of conversation.messages ?? []) {
      if (message.kind === 'compaction') continue
      const content = message.content ?? ''
      const at = content.toLowerCase().indexOf(q)
      if (at !== -1) {
        matched = true
        snippet = makeSnippet(content, at, q.length)
        break
      }
    }
    if (matched) hits.push({ conversation, snippet })
  }
  return hits
}
