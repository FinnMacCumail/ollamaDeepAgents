/**
 * Human-readable one-liners for NetBox tool calls and whole turns. Pure (runs under node --test).
 * Argument keys were checked against a live tool_use chunk; anything unrecognised falls back to
 * compact JSON, and nothing here throws.
 */

const MAX_LEN = 80

const cut = (s: string, max = MAX_LEN): string => (s.length > max ? `${s.slice(0, max - 1)}…` : s)

const scalar = (v: unknown): string => {
  if (v === null) return 'null'
  if (Array.isArray(v)) return v.map(scalar).join('|')
  if (typeof v === 'object') {
    try { return JSON.stringify(v) } catch { return '{…}' }
  }
  return String(v)
}

const compactJson = (args: unknown): string => {
  try {
    const s = JSON.stringify(args)
    return !s || s === '{}' ? '' : cut(s)
  } catch {
    return ''
  }
}

/** e.g. "dcim.site where tenant_id=5", 'search "Dunder"', "dcim.device #12". */
export function summariseToolCall(name: string, args: Record<string, unknown> | null | undefined): string {
  try {
    const a = args ?? {}
    const type = typeof a.object_type === 'string' ? a.object_type : null

    if (/graphql/i.test(name) && typeof a.query === 'string') {
      return cut(`GraphQL ${a.query.replace(/\s+/g, ' ').trim()}`)
    }
    if (/search/i.test(name) && typeof a.query === 'string') {
      const types = Array.isArray(a.object_types) && a.object_types.length
        ? ` in ${a.object_types.map(scalar).join(', ')}`
        : ''
      return cut(`search "${a.query}"${types}`)
    }
    if (type && a.object_id != null) return cut(`${type} #${scalar(a.object_id)}`)
    if (type) {
      const filters = a.filters && typeof a.filters === 'object' && !Array.isArray(a.filters)
        ? Object.entries(a.filters as Record<string, unknown>).map(([k, v]) => `${k}=${scalar(v)}`)
        : []
      return cut(filters.length ? `${type} where ${filters.join(', ')}` : type)
    }
    return compactJson(a)
  } catch {
    return ''
  }
}

/** e.g. "3 NetBox calls · 1 error · 1m 14s". `elapsedLabel` is already formatted. */
export function summariseTurn(calls: Array<{ status: string }>, elapsedLabel: string): string {
  const n = calls.length
  const errors = calls.filter(c => c.status === 'validation_error' || c.status === 'api_error').length
  const running = calls.filter(c => c.status === 'pending').length
  const parts = [n === 0 ? 'No NetBox calls' : `${n} NetBox call${n === 1 ? '' : 's'}`]
  if (errors) parts.push(`${errors} error${errors === 1 ? '' : 's'}`)
  if (running) parts.push(`${running} running`)
  if (elapsedLabel) parts.push(elapsedLabel)
  return parts.join(' · ')
}
