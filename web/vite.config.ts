import { defineConfig } from 'vite'

// GitHub Pages sirve el proyecto en /concurre/.
export default defineConfig({ base: './', build: { target: 'es2022', assetsInlineLimit: 0 } })
