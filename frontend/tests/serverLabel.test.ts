import test from 'node:test'
import assert from 'node:assert/strict'
import { backendLabel, serverLabel, serverProtocol } from '../utils/serverLabel.ts'

test('the server names itself', () => {
  assert.equal(serverLabel('strata', 'llamacpp'), 'Strata')
  assert.equal(serverLabel(' Strata ', 'llamacpp'), 'Strata')
  assert.equal(serverProtocol('strata', 'llamacpp'), 'llama.cpp')
})

test('falls back to the configured adapter', () => {
  assert.equal(serverLabel(null, 'llamacpp'), 'llama.cpp')
  assert.equal(serverLabel('', 'ollama'), 'Ollama')
  assert.equal(serverLabel(undefined, 'something-new'), 'something-new')
  assert.equal(serverProtocol(null, 'llamacpp'), null)
  assert.equal(serverProtocol('llama-server', 'llamacpp'), null)
  assert.equal(backendLabel('LLAMACPP'), 'llama.cpp')
})
