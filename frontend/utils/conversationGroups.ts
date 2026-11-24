/**
 * Group conversations by recency for the sidebar. Pure: no Nuxt imports, so it runs under
 * `node --test` (see tests/conversationGroups.test.ts).
 */

export interface ConversationGroup<T> {
  key: string
  label: string
  items: T[]
}

const DAY_MS = 86_400_000

const startOfDay = (d: Date): number =>
  new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()

/**
 * Buckets, in order: Pinned, Today, Yesterday, Previous 7 days, Previous 30 days, then one
 * group per calendar month (newest first). Day boundaries are local midnight, not 24 h windows.
 * Input order is preserved inside each group; empty groups are omitted.
 */
export function groupConversations<T extends { updatedAt: string; pinned?: boolean }>(
  items: T[],
  now: Date
): ConversationGroup<T>[] {
  const today = startOfDay(now)
  const fixed: Record<string, ConversationGroup<T>> = {
    pinned: { key: 'pinned', label: 'Pinned', items: [] },
    today: { key: 'today', label: 'Today', items: [] },
    yesterday: { key: 'yesterday', label: 'Yesterday', items: [] },
    week: { key: 'week', label: 'Previous 7 days', items: [] },
    month: { key: 'month', label: 'Previous 30 days', items: [] }
  }
  const months = new Map<string, ConversationGroup<T>>()
  const undated: ConversationGroup<T> = { key: 'older', label: 'Older', items: [] }

  for (const item of items) {
    if (item.pinned) {
      fixed.pinned.items.push(item)
      continue
    }
    const t = Date.parse(item.updatedAt)
    if (Number.isNaN(t)) {
      undated.items.push(item)
      continue
    }
    const date = new Date(t)
    const days = Math.round((today - startOfDay(date)) / DAY_MS)
    if (days <= 0) fixed.today.items.push(item)
    else if (days === 1) fixed.yesterday.items.push(item)
    else if (days <= 7) fixed.week.items.push(item)
    else if (days <= 30) fixed.month.items.push(item)
    else {
      const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
      let group = months.get(key)
      if (!group) {
        group = {
          key,
          label: date.toLocaleString('en-US', { month: 'long', year: 'numeric' }),
          items: []
        }
        months.set(key, group)
      }
      group.items.push(item)
    }
  }

  const monthGroups = [...months.values()].sort((a, b) => (a.key < b.key ? 1 : -1))
  return [fixed.pinned, fixed.today, fixed.yesterday, fixed.week, fixed.month, ...monthGroups, undated]
    .filter(g => g.items.length > 0)
}

/** "Just now", "5m ago", "3h ago", "2d ago", then a short date. */
export function relativeTime(iso: string, nowMs: number): string {
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return ''
  const diff = nowMs - t
  const mins = Math.floor(diff / 60_000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(diff / 3_600_000)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(diff / DAY_MS)
  if (days < 7) return `${days}d ago`
  return new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}
