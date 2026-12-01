"""
GastronomIA - Rubros (tipos de cocina) con un solo código por rubro.

Los datos vienen de varias fuentes (OpenStreetMap, Overture, Google, cargas a mano) y traen
el mismo rubro de muchas formas: en inglés y en castellano («pizza» / «pizzeria»), con errores
de tipeo («emapanada», «bueger») o con valores que no son un rubro («-», «de», «av»).

Este módulo es la única fuente de verdad:
- canonizar("Pizza") -> "pizzeria"; canonizar("-") -> None (basura).
- canonizar_lista([...]) -> códigos sin repetir y en el mismo orden (el primero es el principal).
- variantes("pizzeria") -> todos los valores que significan pizzería (para buscar en datos
  que todavía no se normalizaron).

Lo usan la búsqueda de Explorar, el chat, la lista de rubros, las estadísticas, los comercios
y los scripts de carga. scripts/sql_normalizar_rubros.py genera con esto el SQL que limpia la base.
Código puro: se prueba en tests/test_rubros.py.
"""
import re
import unicodedata
from typing import Dict, Iterable, List, Optional

# código canónico -> valores que significan lo mismo (el propio código no hace falta repetirlo)
_GRUPOS: Dict[str, tuple] = {
    "pizzeria": ("pizza", "pizzería", "italian_pizza", "neapolitan", "confiteria_pizza", "regional_pizza",
                 "calzone", "faina", "faina_moscato_pizza"),
    "cafe": ("café", "coffee", "coffee_shop", "coffe_shop", "shop_coffee", "cafe_de_especialidad", "cafetaria",
             "cafeteria", "cafetería", "espresso", "tea", "teahouse", "te", "breakfast", "brunch", "desayunos"),
    "heladeria": ("heladería", "ice_cream", "artisanal_ice_cream", "frozen_yogurt", "helados"),
    "hamburguesa": ("burger", "burguer", "burge", "bueger", "hamburger", "hamburguesas", "hamburguesas_caseras"),
    "sandwicheria": ("sandwichería", "sandwich", "sándwich", "sandiwch", "sub", "subs", "sanguches",
                     "sandwiches_de_milanesa", "bocadillos", "bocateria"),
    "empanadas": ("empanada", "emapanada", "enpanada", "empanadapasta", "empanada:pizza", "fatay"),
    "parrilla": ("steak_house", "barbecue", "grill", "bar_and_grill", "asado", "parrilada", "parrillas_y_minutas",
                 "steak", "meat", "carne", "chivo", "chinchulin", "rinon", "vacio_al_horno", "bondiola", "choripan"),
    "comida_rapida": ("fast_food", "fries", "french_fries", "papas_fritas", "hot_dog", "hotdog", "fried_food",
                      "friture", "lomito", "lomitos", "lomo", "lomos", "chips", "sausage", "popcorn"),
    "pollo": ("chicken", "fried_chicken", "pollos", "pollo_al_spiedo", "spiedo", "wings"),
    "panaderia": ("panadería", "bakery", "bread", "pan", "artisan_bread", "facturas", "medialunas", "chipa",
                  "panaderia_y_cafeteria", "panificados"),
    "pasteleria": ("pastelería", "cake", "dessert", "pastry", "pastries", "postres", "tortas", "dulces",
                   "masas_finas", "cuadraditas", "chocotorta", "flan", "cookie", "donut", "churro", "waffle",
                   "pancake", "panqueque", "panquequera?a", "panquequeria", "crepe", "savory_pancakes",
                   "chocolate", "chocolates", "alfajor", "backlawa", "pie", "tarta", "tartas", "tortitas",
                   "confiteria", "confitería"),
    "italiana": ("italian", "pasta", "pastas", "sorrentinos", "piadina", "pastas_y_carnes", "rustica"),
    "japonesa": ("sushi", "japanese", "ramen"),
    "china": ("chinese",),
    "asiatica": ("asiática", "duck", "asian", "oriental", "korean", "thai", "tailandesa", "taiwanese", "vietnamese",
                 "noodle", "noodles", "dumplings", "wok", "beef_bowl", "bubble_tea"),
    "argentina": ("argentinian", "clasico_porteno", "portena", "locro"),
    "mexicana": ("mexican", "tacos", "tex-mex"),
    "peruana": ("peruvian", "peru"),
    "arabe": ("árabe", "hemmos", "hummus", "humus", "arab", "middle_eastern", "lebanese", "shawarma", "falafel", "kebab", "kebbe", "lajmashin",
              "turkish", "persian", "egipcian", "marroqui"),
    "armenia": ("armenian",),
    "judia": ("israeli", "knishes", "bureka", "bagel"),
    "mediterranea": ("mediterranean",),
    "espanola": ("spanish", "tapas"),
    "francesa": ("french",),
    "alemana": ("german", "bavarian", "centroeuropea"),
    "europea": ("european", "eastern_european", "russian", "eslava", "balkan", "croatian", "griega"),
    "americana": ("american", "diner"),
    "latinoamericana": ("latin_american", "sud_american", "hispanic", "caribbean", "cajun"),
    "brasilena": ("brazilian", "brasilera"),
    "boliviana": ("bolivian",),
    "venezolana": ("venezuelan",),
    "colombiana": ("colombian",),
    "paraguaya": ("paraguayan",),
    "india": ("indian",),
    "internacional": ("international", "international_desayunos_meriendas_menus.ejectivos", "fusion"),
    "mariscos": ("seafood", "fish", "fish_and_chips", "pescado", "ostras"),
    "cerveceria": ("cervecería", "beer", "cerveza", "cerveza_artesanal", "brewery"),
    "vineria": ("vinería", "wine", "vino", "vinos", "alternative_wines", "wine_bar"),
    "saludable": ("salad", "acai", "salads", "organic", "naturista", "raw", "juice", "smothies", "milkshake", "verduras"),
    "vegetariana": ("vegetarian", "platos_vegetarianos"),
    "vegana": ("vegan",),
    "comida_casera": ("homemade_meal", "canteen", "soup", "al_plato_y_para_llevar", "comida_casera_y_comida_rapida", "caseras_realizadas_en_el_dia", "casera",
                      "viandas"),
    "rotiseria": ("rotisería", "comida_preparada"),
    "minutas": ("milanesa", "milanesas", "tortilla", "papa", "potato", "poutine"),
    "picadas": ("picada", "aperitivos", "entradas", "bocados", "snacks", "cheese"),
    "de_autor": ("gourmet", "fine_dining", "contemporanea", "moderno", "bistro"),
    "tenedor_libre": ("buffet",),
    "delicatessen": ("deli",),
    "regional": ("local", "patagonica"),
}

# Valores que no son un rubro: se descartan.
BASURA = frozenset({
    "", "-", "de", "av", "pos", "file", "varios", "seventies", "biblioteca", "bar", "lunch", "dinner",
    "almuerzos", "drink", "drinks", "bebidas", "soda", "alcohol", "otra", "otros", "no_especificado",
})

# Al buscar un rubro, también cuentan estos (el chip «Asiática» incluye la comida china).
_BUSQUEDA_AMPLIADA: Dict[str, tuple] = {"asiatica": ("china",)}


def _clave(valor: object) -> str:
    """'Pizzería ' -> 'pizzeria' (sin tildes, minúsculas, espacios como guion bajo)."""
    t = unicodedata.normalize("NFD", str(valor or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "_", t.strip().lower())


_CANON: Dict[str, str] = {}
for _codigo, _otros in _GRUPOS.items():
    _CANON[_clave(_codigo)] = _codigo
    for _v in _otros:
        _CANON[_clave(_v)] = _codigo
# Con tilde se guarda el mismo valor que sin tilde (_clave las saca), así que alcanza con eso.

CODIGOS = frozenset(_GRUPOS)


def canonizar(valor: object) -> Optional[str]:
    """Código canónico del rubro, o None si no es un rubro. Un valor desconocido se devuelve limpio."""
    k = _clave(valor)
    if k in BASURA or not re.search(r"[a-z]", k):
        return None
    return _CANON.get(k, k)


def canonizar_lista(valores: Optional[Iterable[object]]) -> List[str]:
    """['pizzeria', 'pizza', '-', 'Italian'] -> ['pizzeria', 'italiana']: sin repetir, mismo orden."""
    salida: List[str] = []
    for v in valores or []:
        c = canonizar(v)
        if c and c not in salida:
            salida.append(c)
    return salida


def variantes(valor: object) -> List[str]:
    """Todos los valores que significan este rubro (para buscar en datos sin normalizar)."""
    c = canonizar(valor)
    if not c:
        return []
    codigos = [c] + list(_BUSQUEDA_AMPLIADA.get(c, ()))
    salida: List[str] = []
    for cod in codigos:
        for v in (cod,) + tuple(_GRUPOS.get(cod, ())):
            for forma in (v, _clave(v)):
                if forma not in salida:
                    salida.append(forma)
    return salida


def pares_para_sql() -> List[tuple]:
    """(valor en minúsculas, código o '' si es basura) para la migración de la base."""
    pares = {k: v for k, v in _CANON.items() if k != v}
    for b in BASURA:
        pares[b] = ""
    for cod, otros in _GRUPOS.items():
        for v in otros:                       # también la forma original (con tilde) por si la base la tiene
            pares.setdefault(str(v).strip().lower(), cod)
    return sorted(pares.items())
