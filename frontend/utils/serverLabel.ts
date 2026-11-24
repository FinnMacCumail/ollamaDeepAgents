/**
 * Display name for the model server shown in the status panel.
 *
 * `backend` is the configured adapter (LLM_BACKEND: "llamacpp" | "ollama"), which says how
 * the agent talks to the server, not which server it is. `server` is the name the server
 * reports about itself (for example "strata") and wins when present.
 */
const BACKEND_LABELS: Record<string, string> = {
  llamacpp: 'llama.cpp',
  ollama: 'Ollama'
}

const SERVER_LABELS: Record<string, string> = {
  'llama.cpp': 'llama.cpp',
  llamacpp: 'llama.cpp',
  'llama-server': 'llama.cpp',
  ollama: 'Ollama'
}

const titleCase = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1)

export const backendLabel = (backend: string): string =>
  BACKEND_LABELS[backend.trim().toLowerCase()] ?? backend.trim()

export const serverLabel = (server: string | null | undefined, backend: string): string => {
  const name = (server ?? '').trim()
  if (!name) return backendLabel(backend)
  return SERVER_LABELS[name.toLowerCase()] ?? titleCase(name)
}

/** The adapter, when it adds information the server name does not already give. */
export const serverProtocol = (server: string | null | undefined, backend: string): string | null => {
  const adapter = backendLabel(backend)
  return adapter && adapter !== serverLabel(server, backend) ? adapter : null
}
