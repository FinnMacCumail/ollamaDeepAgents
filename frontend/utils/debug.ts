/**
 * Debug utilities for inspecting conversation state.
 * These functions can be called from browser console for debugging.
 */

/**
 * Dump all conversations from localStorage to console.
 * Usage: Open browser console and run: window.dumpConversations()
 */
export const dumpConversations = () => {
  try {
    const stored = localStorage.getItem('netbox-web-chat-conversations')
    if (!stored) {
      console.log('📭 No conversations in localStorage')
      return
    }

    const conversations = JSON.parse(stored)
    console.log('📚 Conversations in localStorage:', conversations.length)

    conversations.forEach((conv: any, index: number) => {
      console.log(`\n--- Conversation ${index + 1} ---`)
      console.log('ID:', conv.id)
      console.log('Title:', conv.title)
      console.log('Created:', new Date(conv.createdAt).toLocaleString())
      console.log('Updated:', new Date(conv.updatedAt).toLocaleString())
      console.log('Messages:', conv.messages.length)

      if (conv.messages.length > 0) {
        conv.messages.forEach((msg: any, msgIndex: number) => {
          console.log(`  Message ${msgIndex + 1} (${msg.role}):`, msg.content.substring(0, 100))
        })
      }
    })

    return conversations
  } catch (error) {
    console.error('❌ Error reading conversations:', error)
  }
}

/**
 * Clear all conversations from localStorage.
 * Usage: window.clearConversations()
 */
export const clearConversationsDebug = () => {
  if (confirm('⚠️ Delete ALL conversations from localStorage?')) {
    localStorage.removeItem('netbox-web-chat-conversations')
    console.log('✅ Cleared all conversations - reload page to reset')
    return true
  }
  return false
}

/**
 * Replace the stored conversations with 12 demo ones spread over 70 days, then reload.
 * For UI reviews and the Playwright checks: covers a table, nested list, rule, strikethrough,
 * link, code block, three tool calls (one validation error, one truncated result), usage
 * footers, a multi-line question, a long table and a long code block.
 * The server does not know these threads, so the "no memory" banner is expected.
 * Usage: window.seedDemoConversations()
 */
export const seedDemoConversations = (reload = true) => {
  const now = Date.now()
  const HOUR = 3_600_000
  const DAY = 24 * HOUR
  const iso = (agoMs: number) => new Date(now - agoMs).toISOString()

  const usage = (input: number, output: number, ctx: number, elapsed: number, calls: number) => ({
    calls: Array.from({ length: calls }, (_, k) => ({
      callIndex: k + 1,
      inputTokens: Math.round(input / calls),
      outputTokens: Math.round(output / calls),
      cacheRead: Math.round((input / calls) * 0.8),
      prefillTps: 410.2,
      decodeTps: 13.9,
      promptMs: 5200,
      predictedMs: 9100
    })),
    modelCalls: calls,
    promptTokensTotal: input,
    cacheReadTotal: Math.round(input * 0.8),
    completionTokensTotal: output,
    contextStart: 9100,
    contextEnd: ctx,
    contextPeak: ctx,
    compacted: false,
    elapsedS: elapsed,
    runId: null,
    traceUrl: null
  })
  const meta = (input: number, output: number, ctx: number, elapsed: number, calls: number, tools: number) => ({
    elapsedS: elapsed,
    toolCalls: tools,
    modelCalls: calls,
    finishReason: 'stop',
    chars: 900,
    usage: usage(input, output, ctx, elapsed, calls)
  })

  const richAnswer = [
    'Tenant **Dunder-Mifflin** has 4 sites. Three are active and one is planned.',
    '',
    '| Site | Status | Region | Devices | Racks | Prefixes |',
    '|---|---|---|---|---|---|',
    '| DM-Akron | active | Ohio | 12 | 3 | 8 |',
    '| DM-Nashua | active | New Hampshire | 9 | 2 | 6 |',
    '| DM-Scranton | active | Pennsylvania | 31 | 7 | 14 |',
    '| DM-Stamford | planned | Connecticut | 0 | 0 | 2 |',
    '',
    '### How I got this',
    '',
    '1. Resolved the tenant name to id `5` with `netbox_search_objects`.',
    '2. Listed sites with `{"tenant_id": 5}`.',
    '   - a nested bullet that is long enough to wrap onto a second line on a narrow phone screen so the alignment can be checked',
    '',
    '---',
    '',
    '```python',
    'filters = {"tenant_id": 5, "status": ["active", "planned"]}',
    'sites = netbox_get_objects("dcim.site", filters)',
    '```',
    '',
    'See the [NetBox docs](https://docs.netbox.dev/) for ~~old~~ details. Inline `site_id` code.'
  ].join('\n')

  const tools = [
    {
      callId: 'c1',
      name: 'netbox_search_objects',
      args: { query: 'Dunder-Mifflin', object_types: ['tenancy.tenant'] },
      status: 'ok',
      preview: '[{"id":5,"name":"Dunder-Mifflin","slug":"dunder-mifflin"}]'
    },
    {
      callId: 'c2',
      name: 'netbox_get_objects',
      args: { object_type: 'dcim.site', filters: { tenant: 'Dunder-Mifflin' }, fields: ['id', 'name', 'status', 'region'] },
      status: 'validation_error',
      preview: 'TOOL_VALIDATION_ERROR: filter "tenant" takes a slug; use tenant_id for a numeric id'
    },
    {
      callId: 'c3',
      name: 'netbox_get_objects',
      args: { object_type: 'dcim.site', filters: { tenant_id: 5 }, fields: ['id', 'name', 'status', 'region'], limit: 50 },
      status: 'ok',
      preview: 'NETBOX_RESULT count=4 filtered=true\n[{"id":1,"name":"DM-Akron","status":{"value":"active"}},{"id":2,"name":"DM-Nashua"}]',
      truncated: true
    }
  ]

  const longAnswer = [
    'There are 20 devices at DM-Scranton.',
    '',
    '| Device | Role | Status |',
    '|---|---|---|',
    ...Array.from({ length: 20 }, (_, i) => `| dmi01-scranton-sw${String(i + 1).padStart(2, '0')} | access-switch | active |`),
    '',
    '```text',
    ...Array.from({ length: 30 }, (_, i) => `line ${i + 1}: interface GigabitEthernet1/0/${i + 1}`),
    '```'
  ].join('\n')

  const rich = [
    { role: 'user', content: 'List the sites for tenant Dunder-Mifflin with their status.\nAlso include device, rack and prefix counts.\nThanks', timestamp: iso(2 * HOUR) },
    { role: 'assistant', content: richAnswer, timestamp: iso(2 * HOUR - 90_000), toolCalls: tools, meta: meta(41200, 612, 14800, 74.3, 4, 3) },
    { role: 'user', content: 'Which VLANs exist at DM-Nashua?', timestamp: iso(HOUR) },
    { role: 'assistant', content: 'DM-Nashua has **3 VLANs**: `10 (data)`, `20 (voice)` and `99 (mgmt)`.', timestamp: iso(HOUR - 40_000), toolCalls: [tools[0]], meta: meta(30100, 140, 16200, 38.1, 2, 1) }
  ]
  const long = [
    { role: 'user', content: 'Show devices at site DM-Scranton', timestamp: iso(26 * HOUR) },
    { role: 'assistant', content: longAnswer, timestamp: iso(26 * HOUR - 60_000), toolCalls: [tools[2]], meta: meta(22000, 900, 21000, 96.0, 2, 1) }
  ]

  const rows: Array<[string, number, any[]?]> = [
    ['List the sites for tenant Dunder-Mifflin with their statu...', HOUR, rich],
    ['What sites do I have?', 5 * HOUR],
    ['Show devices at site DM-Scranton', 26 * HOUR, long],
    ['Which prefixes are unassigned in VRF prod?', 2 * DAY],
    ['Racks with no devices in Scranton', 3 * DAY],
    ['Cables terminating on dmi01-akron-sw01', 6 * DAY],
    ['IP addresses without a DNS name', 9 * DAY],
    ['Circuits by provider with their commit rates and termination', 15 * DAY],
    ['Device roles and counts', 22 * DAY],
    ['Changelog for DM-Stamford last week', 40 * DAY],
    ['Interfaces down on core routers', 55 * DAY],
    ['VLAN groups per site', 70 * DAY]
  ]

  const conversations = rows.map(([title, age, messages], k) => ({
    id: `seed${k}`.padEnd(32, '0'),
    title,
    messages: messages ?? [
      { role: 'user', content: title, timestamp: iso(age) },
      { role: 'assistant', content: `Short answer for **${title}**.`, timestamp: iso(age - 30_000), meta: meta(12000, 90, 9800, 21.0, 2, 1) }
    ],
    createdAt: iso(age + 60_000),
    updatedAt: iso(age)
  }))

  localStorage.setItem('netbox-web-chat-conversations', JSON.stringify(conversations))
  console.log(`Seeded ${conversations.length} demo conversations`)
  if (reload) location.reload()
  return conversations.length
}

// Make functions available globally for browser console
if (typeof window !== 'undefined') {
  ;(window as any).dumpConversations = dumpConversations
  ;(window as any).clearConversations = clearConversationsDebug
  ;(window as any).seedDemoConversations = seedDemoConversations
}
