import test from 'node:test'
import assert from 'node:assert/strict'
import { summariseToolCall, summariseTurn } from '../utils/toolSummary.ts'

test('the known tools', () => {
  assert.equal(
    summariseToolCall('netbox_get_objects', { object_type: 'dcim.site', filters: { tenant_id: 5 }, fields: ['id'] }),
    'dcim.site where tenant_id=5'
  )
  assert.equal(summariseToolCall('netbox_get_objects', { object_type: 'dcim.site', filters: {} }), 'dcim.site')
  assert.equal(
    summariseToolCall('netbox_search_objects', { query: 'Dunder', object_types: ['tenancy.tenant'] }),
    'search "Dunder" in tenancy.tenant'
  )
  assert.equal(summariseToolCall('netbox_get_object_by_id', { object_type: 'dcim.device', object_id: 12 }), 'dcim.device #12')
  assert.equal(
    summariseToolCall('netbox_get_objects', { object_type: 'dcim.site', filters: { status: ['active', 'planned'], region_id: null } }),
    'dcim.site where status=active|planned, region_id=null'
  )
})

test('graphql queries are flattened and cut', () => {
  const s = summariseToolCall('netbox_graphql', { query: `{\n  site_list(filters: {}) {\n    id name ${'x'.repeat(200)}\n  }\n}` })
  assert.ok(s.startsWith('GraphQL { site_list(filters: {}) { id name'))
  assert.equal(s.length, 80)
})

test('unknown shapes fall back to compact JSON and never throw', () => {
  assert.equal(summariseToolCall('other_tool', { a: 1 }), '{"a":1}')
  assert.equal(summariseToolCall('other_tool', {}), '')
  assert.equal(summariseToolCall('other_tool', null), '')
  assert.equal(summariseToolCall('other_tool', undefined), '')
  const circular: Record<string, unknown> = {}
  circular.self = circular
  assert.equal(summariseToolCall('other_tool', circular), '')
})

test('summariseTurn', () => {
  const ok = { status: 'ok' }
  assert.equal(summariseTurn([ok, { status: 'validation_error' }, ok], '1m 14s'), '3 NetBox calls · 1 error · 1m 14s')
  assert.equal(summariseTurn([ok], '38.1 s'), '1 NetBox call · 38.1 s')
  assert.equal(summariseTurn([ok, { status: 'pending' }], '12.0 s'), '2 NetBox calls · 1 running · 12.0 s')
  assert.equal(summariseTurn([], ''), 'No NetBox calls')
})
