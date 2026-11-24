/**
 * Export a conversation as Markdown. Pure (runs under node --test).
 */

export interface ExportableConversation {
  title: string
  createdAt?: string
  messages: Array<{
    role: 'user' | 'assistant'
    content: string
    timestamp?: string
    kind?: string
    toolCalls?: Array<{ name: string; status: string }>
  }>
}

const stamp = (iso?: string): string => {
  if (!iso) return ''
  const t = Date.parse(iso)
  return Number.isNaN(t) ? '' : ` (${new Date(t).toISOString().replace('T', ' ').slice(0, 16)} UTC)`
}

export function conversationToMarkdown(conversation: ExportableConversation): string {
  const lines: string[] = [`# ${conversation.title || 'Conversation'}`, '']
  for (const m of conversation.messages ?? []) {
    if (m.kind === 'compaction') {
      lines.push('---', '', `_${m.content || 'Context compacted'}_`, '', '---', '')
      continue
    }
    const who = m.kind === 'notice' ? 'System' : m.role === 'user' ? 'You' : 'NetBox Assistant'
    lines.push(`## ${who}${stamp(m.timestamp)}`, '')
    if (m.toolCalls?.length) {
      const tools = m.toolCalls.map(t => `\`${t.name}\` (${t.status})`).join(', ')
      lines.push(`_Tool calls: ${tools}_`, '')
    }
    lines.push(m.content ?? '', '')
  }
  return lines.join('\n').replace(/\n{3,}/g, '\n\n').trimEnd() + '\n'
}

/** A safe file name: lowercase, dashes, at most 60 characters, never empty. */
export function exportFilename(title: string): string {
  const slug = (title || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
    .replace(/-+$/g, '')
  return `${slug || 'conversation'}.md`
}
