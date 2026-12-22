import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  reporter: 'list',
  use: { baseURL: 'http://localhost:4173', locale: 'es-ES', timezoneId: 'Europe/Madrid' },
  webServer: { command: 'npm run preview', url: 'http://localhost:4173' },
  projects: [
    { name: 'escritorio', use: { ...devices['Desktop Chrome'] } },
    { name: 'movil', use: { ...devices['Pixel 7'] } },
    { name: 'oscuro', use: { ...devices['Desktop Chrome'], colorScheme: 'dark' } },
  ],
})
