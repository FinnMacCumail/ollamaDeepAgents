// https://nuxt.com/docs/api/configuration/nuxt-config
//
// Ports (defined ONCE here for the frontend side; the backend side is WEB_PORT in
// src/web/config.py): backend 8010, frontend 3010. 8000 is NetBox, 8001/8002 the
// claude-agentic-sdk app, 58123 llama-server, 11434 Ollama.
const THEME_BOOT_SCRIPT = `(function(){try{
var t=localStorage.getItem('netbox-web-chat-theme')||'auto';
var d=t==='dark'||(t==='auto'&&matchMedia('(prefers-color-scheme: dark)').matches);
var h=document.documentElement;if(d)h.classList.add('dark');
var u=JSON.parse(localStorage.getItem('netbox-web-chat-ui')||'{}');
if(u&&u.sidebarCollapsed)h.dataset.sidebar='collapsed';
}catch(e){}})();`

export default defineNuxtConfig({
  compatibilityDate: '2025-07-15',
  devtools: { enabled: true },

  modules: [
    '@nuxtjs/tailwindcss'
  ],

  css: ['~/assets/css/main.css'],

  runtimeConfig: {
    public: {
      wsUrl: process.env.NUXT_PUBLIC_WS_URL || 'ws://localhost:8010/ws/chat',
      apiUrl: process.env.NUXT_PUBLIC_API_URL || 'http://localhost:8010'
    }
  },

  typescript: {
    strict: true,
    typeCheck: false,  // vue-tsc left off, as in the claude-agentic-sdk frontend
    // tests/*.test.ts import the pure utils with an explicit .ts extension so they run under
    // `node --experimental-strip-types --test` (npm test) without a test framework.
    tsConfig: { compilerOptions: { allowImportingTsExtensions: true } }
  },

  // The browser talks straight to FastAPI (no Nitro proxy), so this flag is not
  // strictly needed; kept for parity with the source app.
  nitro: {
    experimental: {
      websocket: true
    }
  },

  app: {
    head: {
      title: 'RTF research — NetBox Web Chat',
      meta: [
        { charset: 'utf-8' },
        // viewport-fit=cover exposes the safe-area insets; interactive-widget makes the
        // on-screen keyboard resize the layout on Chromium (the composer stays visible).
        { name: 'viewport', content: 'width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content' },
        { name: 'description', content: 'RTF research: local-LLM chat over NetBox infrastructure data' }
      ],
      link: [
        { rel: 'icon', type: 'image/svg+xml', href: '/logo.svg' }
      ],
      script: [
        {
          // Runs before first paint so the stored theme and the collapsed sidebar never
          // flash. Reads the same localStorage keys as ThemeToggle.vue and useUiState.ts.
          innerHTML: THEME_BOOT_SCRIPT,
          tagPosition: 'head'
        }
      ]
    }
  },

  devServer: {
    port: 3010
  },

  imports: {
    dirs: ['types', 'utils']
  }
})
