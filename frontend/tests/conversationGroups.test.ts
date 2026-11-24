import test from 'node:test'
import assert from 'node:assert/strict'
import { groupConversations, relativeTime } from '../utils/conversationGroups.ts'

const now = new Date(2026, 10, 23, 15, 0, 0) // 23 Nov 2026, 15:00 local
const at = (y: number, m: number, d: number, h = 12, min = 0) => new Date(y, m, d, h, min).toISOString()
const conv = (id: string, updatedAt: string, pinned = false) => ({ id, updatedAt, pinned })

test('buckets by local calendar day, not 24 h windows', () => {
  const groups = groupConversations([
    conv('today', at(2026, 10, 23, 0, 5)),
    conv('late-yesterday', at(2026, 10, 22, 23, 59)),
    conv('week', at(2026, 10, 18)),
    conv('eight-days', at(2026, 10, 15)),
    conv('forty-days', at(2026, 9, 14))
  ], now)
  assert.deepEqual(groups.map(g => g.key), ['today', 'yesterday', 'week', 'month', '2026-10'])
  assert.equal(groups[1].items[0].id, 'late-yesterday')
  assert.equal(groups[3].items[0].id, 'eight-days')
  assert.equal(groups[4].label, 'October 2026')
})

test('pinned come first whatever their age, and empty groups are omitted', () => {
  const groups = groupConversations([
    conv('a', at(2026, 10, 23)),
    conv('old-pinned', at(2026, 5, 1), true)
  ], now)
  assert.deepEqual(groups.map(g => g.key), ['pinned', 'today'])
  assert.equal(groups[0].items[0].id, 'old-pinned')
})

test('month groups are newest first and keep input order inside', () => {
  const groups = groupConversations([
    conv('sep-b', at(2026, 8, 20)),
    conv('jul', at(2026, 6, 2)),
    conv('sep-a', at(2026, 8, 3))
  ], now)
  assert.deepEqual(groups.map(g => g.key), ['2026-09', '2026-07'])
  assert.deepEqual(groups[0].items.map(i => i.id), ['sep-b', 'sep-a'])
})

test('an unparseable date lands in Older instead of throwing', () => {
  const groups = groupConversations([conv('bad', 'not-a-date')], now)
  assert.deepEqual(groups.map(g => g.key), ['older'])
})

test('relativeTime', () => {
  const n = now.getTime()
  assert.equal(relativeTime(new Date(n - 20_000).toISOString(), n), 'Just now')
  assert.equal(relativeTime(new Date(n - 5 * 60_000).toISOString(), n), '5m ago')
  assert.equal(relativeTime(new Date(n - 3 * 3_600_000).toISOString(), n), '3h ago')
  assert.equal(relativeTime(new Date(n - 2 * 86_400_000).toISOString(), n), '2d ago')
  assert.match(relativeTime(at(2026, 8, 3), n), /Sep.* 2026/)
  assert.equal(relativeTime('nope', n), '')
})
