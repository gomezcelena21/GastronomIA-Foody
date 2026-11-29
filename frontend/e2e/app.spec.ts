import { test, expect, type Page } from '@playwright/test'

// Simula la API para que las pruebas de interfaz no dependan de PostgreSQL.
async function apiBasica(page: Page) {
  // Ninguna prueba debe llegar a un backend real: un 401 de un servidor local
  // cerraría la sesión y haría fallar el test por un motivo ajeno a la interfaz.
  // Playwright usa la ruta registrada más recientemente, así que las de cada prueba
  // tienen prioridad sobre esta.
  await page.route('**/api/**', route => route.fulfill({ json: {} }))
  await page.route('https://accounts.google.com/**', route => route.abort())
  await page.route('**/api/provinces', route => route.fulfill({
    json: { provinces: [{ name: 'Buenos Aires', count: 10 }] },
  }))
}

async function entrarComoInvitado(page: Page) {
  await page.goto('/chat')
  await page.getByRole('button', { name: 'Continuar sin registrarme' }).click({ timeout: 20_000 })
  await expect(page.locator('.shell')).toBeVisible()
}

// Token de prueba con la misma forma que el real: el primer tramo es un JSON en base64 con el vencimiento (exp).
const tokenPrueba = (segundos: number) =>
  Buffer.from(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + segundos })).toString('base64url') + '.firma'

// Siembra una cuenta ya autenticada. Se siembra una sola vez: addInitScript corre en
// cada navegación y, si no, volvería a guardar el token justo después de cerrar sesión.
const guardarSesion = async (page: Page, segundos: number) => {
  await page.addInitScript(([t, u]) => {
    if (sessionStorage.getItem('e2e_sesion_sembrada')) return
    sessionStorage.setItem('e2e_sesion_sembrada', '1')
    localStorage.setItem('foody_token', t)
    localStorage.setItem('foody_user', u)
  }, [tokenPrueba(segundos), JSON.stringify({ id_usuario: 42, nombre: 'Ana', email: 'ana@example.com', comercio: false, admin: false })])
}

test.describe('Acceso y chat', () => {
  test('el login muestra Google y el acceso sin registro', async ({ page }) => {
    await apiBasica(page)
    await page.goto('/chat')
    await expect(page.getByRole('heading', { name: /Hola, soy/ })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('button', { name: 'Continuar sin registrarme' })).toBeVisible({ timeout: 20_000 })
    await expect(page.locator('.gwrap')).toBeAttached()
  })

  test('el invitado entra y Foody responde con tarjetas reales', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/chat', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      await route.fulfill({
        json: {
          response: 'Te recomiendo «La Prueba», en Palermo.',
          session_id: 's1',
          validada: true,
          id_conversacion: 1,
          restaurants: [{
            restaurant_id: 1, name: 'La Prueba', neighborhood: 'Palermo', city: 'CABA',
            cuisine_type: ['pizzeria'], source_name: 'OpenStreetMap',
            features: { has_gluten_free_options: true },
          }],
        },
      })
    })

    await entrarComoInvitado(page)
    await page.getByPlaceholder('Escribí tu mensaje…').fill('pizzería sin TACC en Palermo')
    await page.getByPlaceholder('Escribí tu mensaje…').press('Enter')

    await expect(page.getByText(/Te recomiendo «La Prueba»/)).toBeVisible()
    await expect(page.locator('.card').filter({ hasText: 'La Prueba' })).toBeVisible()
    await expect(page.locator('.card').filter({ hasText: 'La Prueba' }).getByText('Sin TACC')).toBeVisible()
  })
})

test.describe('Saltos de línea en las respuestas', () => {
  // La IA escribe fichas con saltos de línea simples («Dirección: …\nFuente: …»). En Markdown eso es un
  // espacio y quedaban pegadas en un solo renglón. Con dos espacios al final («  \n») no debe quedar doble.
  for (const [caso, salto] of [['salto simple', '\n'], ['salto con dos espacios', '  \n']] as const) {
    test(`cada dato en su renglón (${caso})`, async ({ page }) => {
      const respuesta = ['«Bodegón de Prueba»', 'Dirección: Av. de Ejemplo 123', 'Teléfono: +54 351 555 0101',
        'Fuente: Datos de ejemplo'].join(salto)
      await apiBasica(page)
      await page.route('**/api/chat', async route => {
        if (route.request().method() !== 'POST') return route.continue()
        await route.fulfill({ json: { response: respuesta, session_id: 's1', validada: true, id_conversacion: 1, restaurants: [] } })
      })
      await entrarComoInvitado(page)
      await page.getByPlaceholder('Escribí tu mensaje…').fill('Opciones sin TACC en Córdoba')
      await page.getByPlaceholder('Escribí tu mensaje…').press('Enter')

      const parrafo = page.locator('.bub p').filter({ hasText: 'Bodegón de Prueba' })
      await expect(parrafo).toBeVisible()
      // 4 datos = 4 renglones: ni pegados (1) ni con renglones en blanco en el medio (7)
      const renglones = await parrafo.evaluate(p => {
        const alto = parseFloat(getComputedStyle(p).lineHeight)
        return Math.round(p.getBoundingClientRect().height / alto)
      })
      expect(renglones).toBe(4)
      // y cada dato empieza en un renglón más abajo que el anterior
      const arriba = (t: string) => parrafo.evaluate((p, texto) => {
        const recorrer = document.createTreeWalker(p, NodeFilter.SHOW_TEXT)
        for (let n = recorrer.nextNode(); n; n = recorrer.nextNode()) {
          const i = n.textContent!.indexOf(texto)
          if (i >= 0) {
            const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1)
            return r.getBoundingClientRect().top
          }
        }
        return -1
      }, t)
      const tops = [await arriba('Bodegón'), await arriba('Dirección'), await arriba('Teléfono'), await arriba('Fuente')]
      for (let i = 1; i < tops.length; i++) expect(tops[i]).toBeGreaterThan(tops[i - 1])
    })
  }
})

test.describe('Respuesta sin IA', () => {
  test('la advertencia alimentaria se ve como párrafo aparte, no dentro del último ítem', async ({ page }) => {
    const advertencia = 'La información disponible no garantiza la ausencia de contaminación cruzada. Confirmá con el local antes de ir.'
    // Mismo formato que arma construir_respuesta_segura (backend/diseno.py).
    const respuesta = 'Dale, mirá lo que encontré para lugares con opciones sin TACC en Córdoba:\n' +
      '1. La Prueba · Nueva Córdoba, Córdoba · pizzería (Fuente: OpenStreetMap contributors)\n' +
      '   Motivo: está en Nueva Córdoba y figura con opciones sin TACC en la fuente\n' +
      '2. El Otro · Córdoba (Fuente: Google Places)\n' +
      '   Motivo: está en Córdoba y figura con opciones sin TACC en la fuente\n\n' +
      advertencia
    await apiBasica(page)
    await page.route('**/api/chat', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      await route.fulfill({ json: { response: respuesta, session_id: 's1', validada: true, id_conversacion: 1, restaurants: [] } })
    })
    await entrarComoInvitado(page)
    await page.getByPlaceholder('Escribí tu mensaje…').fill('Opciones sin TACC en Córdoba')
    await page.getByPlaceholder('Escribí tu mensaje…').press('Enter')

    const burbuja = page.locator('.bub').filter({ hasText: 'El Otro' })
    await expect(burbuja.locator('li')).toHaveCount(2)
    await expect(burbuja.locator('li').last()).not.toContainText('contaminación cruzada')
    await expect(burbuja.locator('ol + p')).toHaveText(advertencia)
  })
})

test.describe('Menú superior', () => {
  for (const ancho of [641, 700, 830, 900]) {
    test(`a ${ancho} px entran todas las pestañas, sin barra horizontal`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 800 })
      await apiBasica(page)
      await entrarComoInvitado(page)
      const menu = page.locator('aside')
      const { scroll, client } = await menu.evaluate(e => ({ scroll: e.scrollWidth, client: e.clientWidth }))
      expect(scroll).toBeLessThanOrEqual(client)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(ancho)
      const caja = await menu.boundingBox()
      const perfil = await menu.getByRole('button', { name: /Perfil/ }).boundingBox()
      expect(perfil!.x + perfil!.width).toBeLessThanOrEqual(caja!.x + caja!.width)
    })
  }
})

test.describe('Explorar', () => {
  test('muestra resultados, filtros y mapa', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/restaurants?**', route => route.fulfill({
      json: {
        total: 1,
        results: [{
          restaurant_id: 7, name: 'Mapa Feliz', neighborhood: 'Belgrano', city: 'CABA',
          latitude: -34.56, longitude: -58.45, cuisine_type: ['cafe'],
          features: { has_vegan_options: true }, source_name: 'BA Data',
        }],
      },
    }))

    await entrarComoInvitado(page)
    await page.getByRole('button', { name: /Explorar/ }).click()

    await expect(page.locator('.li').filter({ hasText: 'Mapa Feliz' })).toBeVisible()
    await expect(page.locator('iframe[title="mapa"]')).toBeVisible()
    await expect(page.getByText('1 lugar').first()).toBeVisible()
  })

  test('el lugar no se repite cuando barrio y ciudad coinciden', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/restaurants?**', route => route.fulfill({
      json: {
        total: 2,
        results: [
          { restaurant_id: 8, name: 'Pizza Serrana', neighborhood: 'Córdoba', city: 'Cordoba', cuisine_type: ['pizzeria'] },
          { restaurant_id: 9, name: 'Bodegón Sur', neighborhood: 'Lanús Oeste', city: 'Lanús Oeste (Lanús)', cuisine_type: ['comida_casera'] },
        ],
      },
    }))

    await entrarComoInvitado(page)
    await page.getByRole('button', { name: /Explorar/ }).click()

    const serrana = page.locator('.li').filter({ hasText: 'Pizza Serrana' })
    await expect(serrana).toContainText('📍 Córdoba')
    await expect(serrana).not.toContainText('Córdoba, Cordoba')
    const bodegon = page.locator('.li').filter({ hasText: 'Bodegón Sur' })
    await expect(bodegon).toContainText('📍 Lanús Oeste (Lanús)')
    await expect(bodegon).not.toContainText('Lanús Oeste, Lanús Oeste')
  })
})

test.describe('Comercios', () => {
  test('una cuenta con comercio llega al panel y puede cargar sus datos', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/provinces', route => route.fulfill({
      json: { provinces: [{ name: 'Buenos Aires', count: 10 }] },
    }))
    // GSI simulado: dibuja un botón y devuelve un credential falso.
    await page.route('https://accounts.google.com/**', route => route.fulfill({
      contentType: 'application/javascript',
      body: `
        window.google = { accounts: { id: {
          initialize: function (o) { window.__googleCallback = o.callback },
          renderButton: function (el) {
            var b = document.createElement('button')
            b.type = 'button'
            b.textContent = 'Continuar con Google'
            b.onclick = function () { window.__googleCallback({ credential: 'credential-de-prueba-123456' }) }
            el.appendChild(b)
          }
        } } };
      `,
    }))
    await page.route('**/api/auth/google', route => route.fulfill({
      json: {
        token: 'token.de.prueba',
        usuario: { id_usuario: 42, nombre: 'Ana', email: 'ana@example.com', comercio: true, admin: false },
      },
    }))
    await page.route('**/api/comercio/mio', route => route.fulfill({
      json: { comercio: null },
    }))

    await page.goto('/chat')
    // El GSI real dibuja un solo botón; el simulador puede dibujar dos por el
    // doble montaje de React StrictMode, así que se usa el primero.
    await page.getByRole('button', { name: 'Continuar con Google' }).first().click({ timeout: 20_000 })

    // Al iniciar sesión se abre el chat directo (ya no se pregunta si es usuario o comercio).
    await expect(page.locator('.shell')).toBeVisible()
    await expect(page.getByText(/Cómo querés usar GastronomIA/)).toHaveCount(0)
    // El comercio se maneja desde Perfil → Mi comercio. La cuenta ya tiene uno asociado: "Ir a mi comercio".
    await page.getByRole('button', { name: 'Perfil' }).click()
    await page.getByRole('button', { name: /mi comercio/i }).click()

    await expect(page.getByRole('heading', { name: 'Mi comercio' })).toBeVisible()
    await expect(page.getByText('Datos del comercio')).toBeVisible()
    await expect(page.locator('.ex-grid input[type="text"]').first()).toBeVisible()
  })
})

test.describe('Sesión recordada', () => {
  test('quien ya inició sesión entra directo al chat, sin login ni elegir usuario o comercio', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/auth/me', route => route.fulfill({ json: { email: 'ana@example.com', nombre: 'Ana', consultas_restantes: 10 } }))
    await guardarSesion(page, 3600)
    await page.goto('/chat')
    await expect(page.locator('.shell')).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('button', { name: 'Continuar sin registrarme' })).toHaveCount(0)
    await expect(page.getByText(/Cómo querés usar GastronomIA/)).toHaveCount(0)
  })

  test('si la sesión venció, se muestra el inicio de sesión', async ({ page }) => {
    await apiBasica(page)
    await guardarSesion(page, -60)
    await page.goto('/chat')
    await expect(page.getByRole('button', { name: 'Continuar sin registrarme' })).toBeVisible({ timeout: 20_000 })
  })

  test('si el servidor rechaza el token (401), se vuelve al inicio de sesión', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/auth/me', route => route.fulfill({ status: 401, json: { detail: 'Tu sesión no es válida o venció.' } }))
    await guardarSesion(page, 3600)
    await page.goto('/chat')
    await expect(page.getByRole('button', { name: 'Continuar sin registrarme' })).toBeVisible({ timeout: 20_000 })
  })

  test('cerrar sesión borra la sesión guardada', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/auth/me', route => route.fulfill({ json: { email: 'ana@example.com', nombre: 'Ana', consultas_restantes: 10 } }))
    await guardarSesion(page, 3600)
    await page.goto('/perfil')
    await page.getByRole('button', { name: 'Cerrar sesión' }).click()
    await page.waitForURL('**/')
    expect(await page.evaluate(() => localStorage.getItem('foody_token'))).toBeNull()
  })
})

test.describe('Conversaciones', () => {
  test('se puede empezar un chat nuevo y volver a una conversación anterior', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/auth/me', route => route.fulfill({ json: { email: 'ana@example.com', nombre: 'Ana', consultas_restantes: 10 } }))
    await page.route('**/api/chat/conversaciones', route => route.fulfill({
      json: {
        conversaciones: [
          { chat_id: 'principal', titulo: 'Parrillas en Recoleta', mensajes: 2 },
          { chat_id: 'chat_1', titulo: 'Opciones sin TACC', mensajes: 2 },
        ],
      },
    }))
    await page.route('**/api/chat/historial**', route => {
      const id = new URL(route.request().url()).searchParams.get('chat_id')
      const mensajes = id === 'chat_1'
        ? [{ rol: 'usuario', contenido: '¿Opciones sin TACC?' }, { rol: 'asistente', contenido: 'Sí, en Palermo hay varias.' }]
        : [{ rol: 'usuario', contenido: 'Parrillas en Recoleta' }, { rol: 'asistente', contenido: 'Te recomiendo La Cabrera.' }]
      route.fulfill({ json: { mensajes, chat_id: id, titulo: '' } })
    })

    await guardarSesion(page, 3600)
    await page.goto('/chat')

    // Al entrar se retoma la conversación más reciente y la lista permite abrir otra anterior.
    await expect(page.getByText('Te recomiendo La Cabrera.')).toBeVisible({ timeout: 20_000 })
    await page.getByLabel('Conversaciones anteriores').selectOption('chat_1')
    await expect(page.getByText('Sí, en Palermo hay varias.')).toBeVisible()
    await expect(page.getByText('Te recomiendo La Cabrera.')).toHaveCount(0)

    // «Nuevo chat» deja el hilo limpio, con el saludo y las sugerencias.
    await page.getByRole('button', { name: /Nuevo chat/ }).click()
    await expect(page.getByText('Sí, en Palermo hay varias.')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Restaurantes en Palermo' })).toBeVisible()
  })
})

// ---------------------------------------------------------------- tarjetas, ingreso y ficha
const LOCALES_UI = [
  { restaurant_id: 11, name: 'Panificadora del Centro', city: 'Córdoba', province: 'Córdoba', cuisine_type: ['panaderia'], category: 'restaurant',
    has_gluten_free_options: true, features: { has_gluten_free_options: true } },
  { restaurant_id: 12, name: 'Café Martínez', city: 'Córdoba', province: 'Córdoba', cuisine_type: ['cafe', 'coffee_shop'], category: 'cafe',
    has_vegetarian_options: true, features: { has_vegetarian_options: true } },
  { restaurant_id: 13, name: 'Grido', city: 'Sin confirmar', province: 'Córdoba', cuisine_type: ['heladeria', 'ice_cream'], category: 'restaurant',
    has_vegan_options: true, features: { has_vegan_options: true } },
  { restaurant_id: 14, name: 'La Birra Bar', city: 'Sin confirmar', province: null, cuisine_type: [], category: 'bar', features: {} },
]

test.describe('Tarjetas y lista de Explorar', () => {
  test('ícono y nombre del rubro, ubicación sin «Sin confirmar» y etiquetas alimentarias', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/restaurants?**', route => route.fulfill({ json: { results: LOCALES_UI, total: 4 } }))
    await page.route('**/api/chat', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      await route.fulfill({ json: { response: 'Mirá estos lugares.', session_id: 's1', validada: true, id_conversacion: 1, restaurants: LOCALES_UI } })
    })
    await entrarComoInvitado(page)
    await page.getByPlaceholder('Escribí tu mensaje…').fill('algo en Córdoba')
    await page.getByPlaceholder('Escribí tu mensaje…').press('Enter')

    const tarjeta = (n: string) => page.locator('.card').filter({ hasText: n })
    const lista = (n: string) => page.locator('.li').filter({ hasText: n })
    // Chat: tarjetas
    await expect(tarjeta('Panificadora del Centro').locator('.pic span')).toHaveText('🥐')
    await expect(tarjeta('Panificadora del Centro')).toContainText('Panadería')
    await expect(tarjeta('Café Martínez')).toContainText('Café')
    await expect(tarjeta('Café Martínez')).not.toContainText('coffee')
    await expect(tarjeta('Grido').locator('.pic span')).toHaveText('🍦')
    await expect(tarjeta('Grido')).toContainText('📍 Córdoba')
    await expect(tarjeta('La Birra Bar').locator('.pic span')).toHaveText('🍸')
    await expect(tarjeta('La Birra Bar')).toContainText('Zona no informada')
    await expect(page.locator('.card')).not.toContainText(['Sin confirmar'])
    await expect(tarjeta('Panificadora del Centro').locator('.tags')).toContainText('Sin TACC')
    await expect(tarjeta('Café Martínez').locator('.tags')).toContainText('Vegetariano')
    await expect(tarjeta('Grido').locator('.tags')).toContainText('Vegano')
    await expect(tarjeta('La Birra Bar').locator('.tags')).toHaveCount(0)
    // Explorar: lista
    await page.locator('aside button', { hasText: 'Explorar' }).click()
    await expect(lista('Panificadora del Centro').locator('.th')).toHaveText('🥐')
    await expect(lista('Panificadora del Centro')).toContainText('Panadería')
    await expect(lista('Grido')).toContainText('Heladería')
    await expect(lista('Grido')).not.toContainText('Sin confirmar')
    await expect(lista('La Birra Bar')).toContainText('Bar')
    await expect(lista('La Birra Bar')).toContainText('Zona no informada')
    await expect(lista('Grido').locator('.tags')).toContainText('Vegano')
  })

  test('la ficha muestra el teléfono con formato parejo y «Contactar» llama al primer número', async ({ page }) => {
    await apiBasica(page)
    await page.route('**/api/establecimientos/11', route => route.fulfill({ json: {
      name: 'Panificadora del Centro', city: 'Córdoba', phone: '+54 351 535 3910 x1; 0351 555‑0202', features: {}, source: { name: 'Overture Maps Foundation' } } }))
    await page.route('**/api/chat', async route => {
      if (route.request().method() !== 'POST') return route.continue()
      await route.fulfill({ json: { response: 'Mirá.', session_id: 's1', validada: true, id_conversacion: 1, restaurants: LOCALES_UI.slice(0, 1) } })
    })
    await entrarComoInvitado(page)
    await page.getByPlaceholder('Escribí tu mensaje…').fill('panaderías en Córdoba')
    await page.getByPlaceholder('Escribí tu mensaje…').press('Enter')
    await page.locator('.card').first().getByRole('button', { name: /Ver ficha/ }).click()
    const ficha = page.locator('.ficha')
    await expect(ficha).toContainText('📞 +54 351 535-3910 x1 / 0351 555-0202')
    await expect(ficha.getByRole('link', { name: /Contactar/ })).toHaveAttribute('href', 'tel:+543515353910')
  })
})

test.describe('Ingreso', () => {
  for (const ancho of [390, 830, 1366]) {
    test(`a ${ancho} px: Foody sin fondo gris y la franja de colores no pisa el texto`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: ancho === 390 ? 844 : 900 })
      await apiBasica(page)
      await page.goto('/chat')
      await page.getByRole('button', { name: 'Continuar sin registrarme' }).waitFor({ timeout: 20_000 })
      const img = page.locator('.auth img')
      await expect(img).toHaveAttribute('src', /foody-recorte/)
      expect(await img.evaluate(e => getComputedStyle(e).mixBlendMode)).toBe('normal')
      const texto = await page.locator('.opts small').boundingBox()
      const escena = await page.locator('.scene').boundingBox()
      // La franja ocupa los últimos ~46 px de la tarjeta: el texto termina antes.
      expect(texto!.y + texto!.height).toBeLessThanOrEqual(escena!.y + escena!.height - 46)
    })
  }
})

test.describe('Ingreso en ventanas bajas', () => {
  // Botón de Google simulado con el alto del real (44 px): sin él, el contenido medía menos que en producción.
  const botonGoogle = (page: Page) => page.addInitScript(() => {
    (window as unknown as { google: unknown }).google = { accounts: { id: {
      initialize: () => {},
      renderButton: (el: HTMLElement) => {
        const b = document.createElement('div')
        b.textContent = 'Continuar con Google'
        b.style.cssText = 'width:280px;height:44px;border:1px solid #dadce0;border-radius:22px'
        el.appendChild(b)
      },
    } } }
  })
  for (const [ancho, alto] of [[894, 521], [390, 667]]) {
    test(`a ${ancho}x${alto}: Foody entero, se puede desplazar y la franja no pisa el texto`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: alto })
      await apiBasica(page)
      await botonGoogle(page)
      await page.goto('/chat')
      await page.getByRole('button', { name: 'Continuar sin registrarme' }).waitFor({ timeout: 20_000 })
      await expect(page.locator('.gwrap')).toContainText('Continuar con Google')
      await page.waitForTimeout(500)                 // fin de la animación del tamaño de Foody
      const m = await page.evaluate(() => {
        const r = (s: string) => document.querySelector(s)!.getBoundingClientRect()
        return { scene: r('.scene'), auth: r('.auth'), img: r('.auth img'), texto: r('.opts small'),
                 alto: document.documentElement.scrollHeight }
      })
      // Nada queda fuera de la tarjeta (antes la cabeza de Foody se cortaba arriba)
      expect(m.img.top).toBeGreaterThanOrEqual(m.scene.top)
      expect(m.auth.top).toBeGreaterThanOrEqual(m.scene.top - 1)
      expect(m.auth.bottom).toBeLessThanOrEqual(m.scene.bottom + 1)
      expect(m.scene.top).toBeGreaterThanOrEqual(0)
      // Lo que no entra en la ventana se alcanza desplazando la página
      expect(m.alto).toBeGreaterThanOrEqual(Math.ceil(m.scene.bottom))
      // La franja ocupa los últimos ~46 px de la tarjeta: el texto termina antes
      expect(m.texto.bottom).toBeLessThanOrEqual(m.scene.bottom - 46)
      // Y al bajar, el último botón y el texto se ven
      await page.locator('.opts small').scrollIntoViewIfNeeded()
      await expect(page.locator('.opts small')).toBeInViewport()
      await expect(page.getByRole('button', { name: 'Continuar sin registrarme' })).toBeInViewport()
    })
  }
})
