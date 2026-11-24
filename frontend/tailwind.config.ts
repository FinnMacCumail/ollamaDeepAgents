import type { Config } from 'tailwindcss'
import plugin from 'tailwindcss/plugin'

// Picked up automatically by @nuxtjs/tailwindcss, which merges its own content globs.
export default <Partial<Config>>{
  // The theme toggle sets class="dark" on <html> (see the inline head script in nuxt.config.ts).
  darkMode: 'class',
  plugins: [
    // `coarse:` targets touch devices, where hover-revealed controls must always be visible.
    plugin(({ addVariant }) => {
      addVariant('coarse', '@media (pointer: coarse)')
    })
  ]
}
