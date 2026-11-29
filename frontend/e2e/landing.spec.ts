import { test, expect } from '@playwright/test'

test.describe('Landing y páginas legales', () => {
  test('la portada muestra marca, cobertura y fuentes con atribución', async ({ page }) => {
    await page.goto('/')

    await expect(page.getByRole('heading', { level: 1 })).toContainText('gastronomía')
    await expect(page.getByText('88.890').first()).toBeVisible()
    await expect(page.getByText('Todo el país').first()).toBeVisible()
    await expect(page.getByText(/© OpenStreetMap contributors/)).toBeVisible()
    await expect(page.getByText(/CC-BY-2.5-AR/)).toBeVisible()
    await expect(page.getByText(/CDLA-Permissive-2.0/)).toBeVisible()
  })

  test('la portada enlaza a privacidad y términos', async ({ page }) => {
    await page.goto('/')
    const privacidad = page.getByRole('link', { name: /política de privacidad/i }).first()
    const terminos = page.getByRole('link', { name: /términos y condiciones/i }).first()
    await expect(privacidad).toHaveAttribute('href', '/privacidad')
    await expect(terminos).toHaveAttribute('href', '/terminos')
  })

  test('la política de privacidad es una página propia', async ({ page }) => {
    await page.goto('/privacidad')
    await expect(page.getByRole('heading', { level: 1, name: 'Política de privacidad' })).toBeVisible()
    await expect(page.getByRole('heading', { name: '2. Qué datos podemos tratar' })).toBeVisible()
    await expect(page.locator('a[href^="mailto:"]').first()).toBeVisible()
    await expect(page).toHaveTitle(/privacidad/i)
  })

  test('los términos y condiciones son una página propia', async ({ page }) => {
    await page.goto('/terminos')
    await expect(page.getByRole('heading', { level: 1, name: 'Términos y condiciones' })).toBeVisible()
    await expect(page.getByText(/Seguridad alimentaria/)).toBeVisible()
    await expect(page.getByRole('heading', { name: '11. Ley aplicable' })).toBeVisible()
    await expect(page).toHaveTitle(/términos/i)
  })
})

const AVISO = 'Proyecto académico independiente. No está afiliado ni respaldado por Google. Google, Google Maps y Gemini son marcas de Google LLC.'

test.describe('Portada: Foody, preguntas de ejemplo y aviso', () => {
  for (const ancho of [390, 830, 1366]) {
    test(`a ${ancho} px: sin barra horizontal, Foody chico y las tarjetas de «Qué es» parejas`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 })
      await page.goto('/')
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(ancho)
      // Foody más chico que antes (en 1366 medía ~540 px de alto; en celular, ~470)
      const foody = await page.locator('.lp-foody').boundingBox()
      expect(foody!.height).toBeLessThanOrEqual(ancho >= 1200 ? 420 : 260)
      // «¿Qué es GastronomIA?»: las tres tarjetas en una fila (o una debajo de otra en celular), ninguna suelta
      const tops = await page.locator('#que-es .lp-tarjeta').evaluateAll(t => t.map(e => Math.round(e.getBoundingClientRect().top)))
      expect(tops).toHaveLength(3)
      if (ancho > 600) expect(new Set(tops).size).toBe(1)
      else expect(new Set(tops).size).toBe(3)
      // «Fuentes»: cuatro tarjetas en filas completas (4, 2×2 o 1 por fila), ninguna suelta
      const fuentes = await page.locator('#fuentes .lp-tarjeta').evaluateAll(t => t.map(e => Math.round(e.getBoundingClientRect().top)))
      expect(fuentes).toHaveLength(4)
      expect(new Set(fuentes).size).toBe(ancho > 980 ? 1 : ancho > 600 ? 2 : 4)
    })
  }

  test('las preguntas de ejemplo abren el chat con la pregunta escrita', async ({ page }) => {
    await page.route('**/api/**', route => route.fulfill({ json: {} }))
    await page.route('https://accounts.google.com/**', route => route.abort())
    await page.goto('/')
    const preguntas = page.getByRole('group', { name: 'Preguntas de ejemplo para Foody' }).getByRole('button')
    await expect(preguntas).toHaveCount(4)
    await preguntas.filter({ hasText: 'Parrillas en Mendoza' }).click()
    await expect(page).toHaveURL(/\/chat$/)
    await page.getByRole('button', { name: 'Continuar sin registrarme' }).click({ timeout: 20_000 })
    await expect(page.getByPlaceholder('Escribí tu mensaje…')).toHaveValue('Parrillas en Mendoza')
  })

  test('el aviso de independencia está en el pie de la portada y de las páginas legales', async ({ page }) => {
    for (const ruta of ['/', '/privacidad', '/terminos']) {
      await page.goto(ruta)
      await expect(page.locator('footer').getByText(AVISO)).toBeVisible()
    }
  })
})
