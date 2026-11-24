import test from 'node:test'
import assert from 'node:assert/strict'
import { searchConversations } from '../utils/conversationSearch.ts'

const items = [
  { id: 1, title: 'Which VLANs exist at DM-Nashua?', messages: [{ content: 'Which VLANs exist at DM-Nashua?' }] },
  { id: 2, title: 'Racks', messages: [{ content: 'q' }, { content: `${'x'.repeat(100)} the voice vlan is 20 ${'y'.repeat(100)}` }] },
  { id: 3, title: 'Sites', messages: [{ content: 'nothing here' }, { content: 'VLAN summary', kind: 'compaction' }] }
]

test('matches title and body, case-insensitively', () => {
  const hits = searchConversations(items, 'vLaN')
  assert.deepEqual(hits.map(h => h.conversation.id), [1, 2])
})

test('snippet surrounds the body match and marks truncation', () => {
  const [, hit] = searchConversations(items, 'vlan')
  assert.match(hit.snippet, /^….*voice vlan is 20.*…$/)
  assert.ok(hit.snippet.length < 90)
})

test('empty or blank query returns nothing', () => {
  assert.deepEqual(searchConversations(items, ''), [])
  assert.deepEqual(searchConversations(items, '   '), [])
})

test('compaction dividers are not searched; no match returns []', () => {
  assert.deepEqual(searchConversations(items, 'summary'), [])
})
