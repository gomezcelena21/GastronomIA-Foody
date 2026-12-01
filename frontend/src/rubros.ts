// Rubros que Foody entiende (mismos códigos que backend/diseno.py → RUBROS).
export const RUBROS: [string, string][] = [
  ['pasteleria', 'Pastelería y dulces'], ['panaderia', 'Panadería'], ['heladeria', 'Heladería'], ['cafe', 'Café'],
  ['pizzeria', 'Pizzería'], ['parrilla', 'Parrilla'], ['hamburguesa', 'Hamburguesas'], ['sandwicheria', 'Sándwiches'],
  ['empanadas', 'Empanadas'], ['italiana', 'Comida italiana'], ['japonesa', 'Comida japonesa / sushi'],
  ['mexicana', 'Comida mexicana'], ['comida_casera', 'Comida casera / viandas'],
  ['saludable', 'Saludable (vegetariano / vegano)'], ['otra', 'Otro rubro gastronómico'],
]
export const nombreRubro = (codigo: string): string => RUBROS.find(r => r[0] === codigo)?.[1] ?? codigo

// ------------------------------------------------------------------ tarjetas y listas
// La base trae el rubro como códigos, a veces repetidos en inglés («pizzeria;pizza», «cafe;coffee_shop»).
// Se pasan a un código propio, sin repetir, con nombre en castellano (con tildes) y un ícono.
const SINONIMOS: Record<string, string> = {
  pizza: 'pizzeria', coffee_shop: 'cafe', ice_cream: 'heladeria', burger: 'hamburguesa', sushi: 'japonesa',
  steak_house: 'parrilla', barbecue: 'parrilla', grill: 'parrilla', italian: 'italiana', argentinian: 'argentina',
  fast_food: 'comida_rapida', sandwich: 'sandwicheria', empanada: 'empanadas', chicken: 'pollo', bakery: 'panaderia',
  brewery: 'cerveceria', wine_bar: 'vineria', seafood: 'mariscos', mexican: 'mexicana', chinese: 'china',
  japanese: 'japonesa', peruvian: 'peruana', vegetarian: 'vegetariana', vegan: 'vegetariana', confiteria: 'pasteleria',
}
const RUBRO: Record<string, [string, string]> = {
  panaderia: ['Panadería', '🥐'], cafe: ['Café', '☕'], pizzeria: ['Pizzería', '🍕'], heladeria: ['Heladería', '🍦'],
  comida_rapida: ['Comida rápida', '🍟'], parrilla: ['Parrilla', '🥩'], cerveceria: ['Cervecería', '🍺'],
  rotiseria: ['Rotisería', '🍗'], pasteleria: ['Pastelería', '🍰'], hamburguesa: ['Hamburguesas', '🍔'],
  sandwicheria: ['Sandwichería', '🥪'], japonesa: ['Japonesa / sushi', '🍣'], argentina: ['Argentina', '🧉'],
  minutas: ['Minutas', '🍳'], italiana: ['Italiana', '🍝'], pollo: ['Pollo', '🍗'], comida_casera: ['Comida casera', '🍲'],
  internacional: ['Internacional', '🌍'], regional: ['Regional', '🍲'], tradicional: ['Tradicional', '🍲'],
  mexicana: ['Mexicana', '🌮'], vegetariana: ['Vegetariana', '🥗'], saludable: ['Saludable', '🥗'],
  mariscos: ['Mariscos', '🦐'], peruana: ['Peruana', '🐟'], vineria: ['Vinería', '🍷'], empanadas: ['Empanadas', '🥟'],
  arabe: ['Árabe', '🥙'], china: ['China', '🥡'], asiatica: ['Asiática', '🥢'],
  // Códigos de backend/rubros.py (un solo código por rubro).
  vegana: ['Vegana', '🌱'], espanola: ['Española', '🥘'], francesa: ['Francesa', '🥐'], alemana: ['Alemana', '🌭'],
  europea: ['Europea', '🍽️'], americana: ['Americana', '🍔'], latinoamericana: ['Latinoamericana', '🌮'],
  brasilena: ['Brasileña', '🍖'], boliviana: ['Boliviana', '🍲'], venezolana: ['Venezolana', '🫓'],
  colombiana: ['Colombiana', '🍲'], paraguaya: ['Paraguaya', '🍲'], india: ['India', '🍛'], armenia: ['Armenia', '🥙'],
  judia: ['Judía', '🥯'], mediterranea: ['Mediterránea', '🫒'], picadas: ['Picadas', '🧀'],
  de_autor: ['De autor', '🍽️'], tenedor_libre: ['Tenedor libre', '🍽️'], delicatessen: ['Delicatessen', '🧀'],
}
// Sin rubro en la base (un tercio de los locales): se mira el nombre y, si no dice nada, la categoría.
const POR_NOMBRE: [RegExp, string][] = [
  [/panad|panific|bakery/, 'panaderia'], [/pizz/, 'pizzeria'], [/helad|gelat/, 'heladeria'],
  [/burger|hamburg/, 'hamburguesa'], [/parrill|asador|asado/, 'parrilla'], [/sushi/, 'japonesa'],
  [/empanad/, 'empanadas'], [/cervec|brew/, 'cerveceria'], [/rotis/, 'rotiseria'], [/pastel|confit/, 'pasteleria'],
  [/\bcafe|coffee|cafeter/, 'cafe'], [/sandwich/, 'sandwicheria'], [/vinoteca|vineria|\bvinos?\b/, 'vineria'],
]
const POR_CATEGORIA: Record<string, [string, string]> = {
  bar: ['Bar', '🍸'], pub: ['Pub', '🍺'], cafe: ['Café', '☕'], restaurant: ['Restaurante', '🍽️'],
}
const plano = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

/** Códigos de rubro sin repetir: ['pizzeria', 'pizza'] -> ['pizzeria']. */
export const rubrosDe = (cocina: string[] | null | undefined): string[] => {
  const out: string[] = []
  for (const c of cocina || []) {
    const k = plano(c).replace(/\s+/g, '_')
    const canon = SINONIMOS[k] || k
    if (canon && !out.includes(canon)) out.push(canon)
  }
  return out
}

/** Nombre para mostrar, con tildes: 'panaderia' -> 'Panadería'. Un código desconocido se muestra prolijo. */
export const etiquetaRubro = (codigo: string): string => {
  const k = SINONIMOS[codigo] || codigo
  if (RUBRO[k]) return RUBRO[k][0]
  const t = k.replace(/_/g, ' ')
  return t.charAt(0).toUpperCase() + t.slice(1)
}

/** Texto del rubro de un local: «Pizzería · Italiana», o la categoría («Bar») si la base no trae rubro. */
export const textoRubro = (cocina: string[] | null | undefined, categoria?: string | null): string => {
  const r = rubrosDe(cocina)
  if (r.length) return r.slice(0, 2).map(etiquetaRubro).join(' · ')
  return POR_CATEGORIA[plano(categoria || '')]?.[0] || 'Gastronomía'
}

/** Ícono del local: por rubro, si no por el nombre («Panificadora…» -> 🥐), si no por la categoría. */
export const iconoRubro = (cocina: string[] | null | undefined, nombre?: string | null, categoria?: string | null): string => {
  for (const c of rubrosDe(cocina)) if (RUBRO[c]) return RUBRO[c][1]
  const n = plano(nombre || '')
  for (const [re, c] of POR_NOMBRE) if (re.test(n)) return RUBRO[c][1]
  return POR_CATEGORIA[plano(categoria || '')]?.[1] || '🍽️'
}
