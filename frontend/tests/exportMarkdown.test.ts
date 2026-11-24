import test from 'node:test'
import assert from 'node:assert/strict'
import { conversationToMarkdown, exportFilename } from '../utils/exportMarkdown.ts'

test('renders every entry kind', () => {
  const md = conversationToMarkdown({
    title: 'Sites',
    messages: [
      { role: 'user', content: 'What sites?', timestamp: '2026-11-23T10:00:00.000Z' },
      { role: 'assistant', content: 'Context compacted', kind: 'compaction' },
      { role: 'assistant', content: 'Careful', kind: 'notice' },
      { role: 'assistant', content: 'Four sites.', toolCalls: [{ name: 'netbox_get_objects', status: 'ok' }] }
    ]
  })
  assert.ok(md.startsWith('# Sites\n\n## You (2026-11-23 10:00 UTC)\n\nWhat sites?\n'))
  assert.match(md, /_Context compacted_/)
  assert.match(md, /## System\n\nCareful/)
  assert.match(md, /## NetBox Assistant\n\n_Tool calls: `netbox_get_objects` \(ok\)_\n\nFour sites\.\n$/)
  assert.doesNotMatch(md, /\n{3,}/)
})

test('file names are safe', () => {
  assert.equal(exportFilename('Sites / tenants: "DM"?'), 'sites-tenants-dm.md')
  assert.equal(exportFilename('///'), 'conversation.md')
  assert.equal(exportFilename(''), 'conversation.md')
  assert.ok(exportFilename('a'.repeat(200)).length <= 63)
})
