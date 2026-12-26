"""Generador estático de En Vivo para MoVeTe.

Lee eventos.json, genera una edición semanal jueves→miércoles y escribe:

- /index.html portada vigente de En Vivo
- /YYYY-MM-DD/index.html edición archivada

Ejemplo local:

python generar_edicion.py --eventos eventos.json --output ../Movete-info/en-vivo
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from edicion import (
    MESES,
    MESES_ABR,
    en_esta_semana,
    etiqueta_dia,
    etiqueta_rango,
    jueves_de_edicion,
    slug_edicion,
    dia_de_salida,
    es_trasnoche,
    hora_trasnoche,
    texto_trasnoche,
)
from imagenes import localizar_imagenes
from carnaval import CORSOS
from semana_santa import CELEBRACIONES
from venues import (venue_sobre, venue_cerrada, venue_info, venue_masivo, venue_canonico, venue_slug, venue_instagram, venue_web, venue_imagen,
                    VENUES_MASIVOS, VENUES_DIRECCIONES, _normalizar)


CAT_LABEL = {
    "teatro": "Teatro",
    "musica": "Música",
    "stand-up": "Stand Up",
    "danza": "Danza",
    "cine": "Cine",
    "infantil": "Infantil",
    "taller": "Taller",
    "a-plasticas": "Artes plásticas",
    "charlas": "Charlas y letras",
    "ferias": "Ferias y fiestas",
    "impro": "Impro",
    "humor": "Humor",
    "otros": "Otros",
}

CATEGORY_ORDER = [
    "stand-up",
    "teatro",
    "musica",
    "danza",
    "infantil",
    "taller",
    "impro",
    "humor",
    "a-plasticas",
    "ferias",
    "charlas",
    "otros",
]

CAT_INTRO_MAIN = (
    "Qué hacer en La Plata esta semana: teatro, música en vivo, stand up, "
    "danza y más espectáculos. Una cartelera cultural nueva cada jueves."
)

CAT_INTRO = {
    "teatro": "Teatro en La Plata esta semana: obras, unipersonales, salas independientes y funciones para agendar.",
    "musica": "Música en vivo en La Plata: recitales, bandas, conciertos y shows para salir esta semana.",
    "stand-up": "Stand up en La Plata: shows de comedia, ciclos y funciones para reírse esta semana.",
    "danza": "Danza en La Plata: espectáculos, funciones y propuestas escénicas de la semana.",
    "infantil": "Espectáculos infantiles en La Plata: teatro, títeres y propuestas para disfrutar en familia.",
    "taller": "Talleres y cursos culturales en La Plata: clínicas, encuentros y capacitaciones de la semana.",
    "impro": "Impro en La Plata: shows de improvisación, humor y teatro espontáneo para esta semana.",
    "humor": "Humor en vivo en La Plata: comedia, monólogos y propuestas para salir a reírse.",
    "a-plasticas": "Artes plásticas en La Plata: muestras, exposiciones, fotografía y artes visuales.",
    "ferias": "Ferias y fiestas en La Plata: ferias de diseño y vinilos, degustaciones, aniversarios de bares y festejos de la semana.",
    "charlas": "Charlas y letras en La Plata: conversatorios, presentaciones de libros, poesía y encuentros literarios de la semana.",
    "otros": "Más cosas para hacer en La Plata: actividades culturales, encuentros y propuestas de la semana.",
}


def postal_address(direccion: str | None) -> dict:
    """PostalAddress para el JSON-LD, siempre presente.

    Google Search Console marca "Falta el campo address (en location)" cuando
    el Place sale solo con name. Antes omitiamos el bloque entero si no
    sabiamos la calle, y eso pasaba con todo lugar que no esta en
    VENUES_DIRECCIONES (12 de 40 eventos en la edicion del 10/09/2026).

    Ahora la direccion sale siempre: si no tenemos la calle, igual decimos
    que es en La Plata, Buenos Aires, Argentina. Es cierto, es lo que Google
    pide, y el streetAddress se suma solo cuando lo conocemos.
    """
    calle, localidad = _separar_localidad(direccion)
    addr = {
        "@type": "PostalAddress",
        "addressLocality": localidad,
        "addressRegion": "Buenos Aires",
        "addressCountry": "AR",
    }
    if calle:
        addr["streetAddress"] = calle
    return addr


# Localidades del Gran La Plata (y Brandsen) que aparecen en las direcciones.
# Punta Lara no está: es parte de Ensenada y se resuelve aparte.
_LOCALIDADES = {n.casefold(): n for n in (
    "La Plata", "Berisso", "Ensenada", "City Bell", "Gonnet", "Villa Elisa",
    "Tolosa", "Ringuelet", "Los Hornos", "Brandsen")}
_LOCALIDADES["manuel b. gonnet"] = "Gonnet"


def _separar_localidad(direccion: str | None) -> tuple[str, str]:
    """'Av. Montevideo y 11, Berisso' -> ('Av. Montevideo y 11', 'Berisso').

    Berisso y Ensenada son otros municipios: decir addressLocality "La Plata"
    en un show de Berisso era un dato falso. Sin localidad escrita, La Plata.
    """
    partes = [x.strip() for x in str(direccion or "").split(",") if x.strip()]
    localidad = ""
    while partes:
        ultima = partes[-1].casefold().rstrip(".")
        if ultima in ("buenos aires", "provincia de buenos aires", "argentina"):
            partes.pop()
        elif ultima == "la plata" or (ultima in _LOCALIDADES and localidad in ("", "La Plata")):
            # "City Bell, La Plata": gana la localidad, que es más precisa.
            if not localidad or localidad == "La Plata":
                localidad = _LOCALIDADES[ultima]
            partes.pop()
        else:
            break
    if not localidad and partes and partes[-1].casefold() == "punta lara":
        localidad = "Ensenada"
    calle = ", ".join(partes)
    if calle.casefold().startswith("ubicación secreta"):
        calle = ""
    return calle, localidad or "La Plata"


def geo_schema(lat: float | None, lng: float | None) -> dict | None:
    """GeoCoordinates para el Place del JSON-LD, solo si la sala tiene
    coordenadas confirmadas en VENUES_DIRECCIONES. Nunca se deducen."""
    if lat is None or lng is None:
        return None
    return {"@type": "GeoCoordinates", "latitude": lat, "longitude": lng}


def normalizar_categorias(eventos: list[dict]) -> list[dict]:
    """Conserva compatibilidad con datos viejos sin publicar Actividades."""
    return [
        {**ev, "categoria": "otros"}
        if ev.get("categoria") == "actividades"
        else ev
        for ev in eventos
    ]


def esc(s: object) -> str:
    return html.escape(str(s or ""), quote=True)


def parse_fecha(s: str) -> datetime:
    s = str(s or "").strip()
    for fmt, largo in (
        ("%Y-%m-%d %H:%M:%S", 19),
        ("%Y-%m-%dT%H:%M:%S", 19),
        ("%Y-%m-%d", 10),
    ):
        try:
            return datetime.strptime(s[:largo], fmt)
        except ValueError:
            continue
    raise ValueError(f"Fecha inválida: {s}")


def cat_label(cat: str) -> str:
    return CAT_LABEL.get(cat or "otros", (cat or "otros").replace("-", " ").title())


def evento_url(ev: dict) -> str:
    return ev.get("url") or ev.get("link") or ""


def evento_lugar(ev: dict) -> str:
    return ev.get("lugar") or ev.get("venue") or ev.get("Venue Name") or ""


def evento_titulo(ev: dict) -> str:
    return ev.get("titulo") or ev.get("title") or ev.get("Title") or "Sin título"


# Recesos de Tres Empanadas (primer y último día sin función, los dos
# incluidos). El show fijo de los viernes no se anuncia en esas fechas.
CIERRES_TRES_EMPANADAS = [
    # Fiestas: "volvemos el 8" (Tres, 26/12/2026).
    (date(2026, 12, 26), date(2027, 1, 7)),
]


def tres_empanadas_cerrado(dia: date) -> bool:
    return any(ini <= dia <= fin for ini, fin in CIERRES_TRES_EMPANADAS)


def evento_fijo_stand_up(referencia: date) -> dict:
    dias_hasta_viernes = (4 - referencia.weekday()) % 7
    viernes = referencia + timedelta(days=dias_hasta_viernes)
    return {
        "titulo": "Sociedad Platense de Stand Up",
        "fecha": f"{viernes.isoformat()} 21:30:00",
        "lugar": "Tres Empanadas Comedia",
        "categoria": "stand-up",
        "url": "https://tresempanadas.com.ar/reservas/",
        "destacado": True,
    }


def viernes_de_ventana(inicio: date) -> date:
    """El viernes que cae dentro de los 7 dias que arrancan en `inicio`."""
    return inicio + timedelta(days=(4 - inicio.weekday()) % 7)


def ventana_vigente(jueves: date, hoy_real: date | None = None) -> date:
    """Primer dia de la ventana de las paginas vigentes: hoy, si cae dentro
    de la edicion; si no (pre-edicion con --hoy a futuro), el jueves."""
    hoy_real = hoy_real or hoy_argentina()
    if jueves <= hoy_real <= jueves + timedelta(days=6):
        return hoy_real
    return jueves


def agregar_evento_fijo_stand_up(eventos: list[dict], referencia: date) -> list[dict]:
    fijo = evento_fijo_stand_up(referencia)
    fecha_fija = fijo["fecha"][:10]
    sin_duplicado = [
        ev for ev in eventos
        if not (
            (
                "sociedad platense de stand up" in evento_titulo(ev).casefold()
                or "tres empanadas" in evento_titulo(ev).casefold()
                or "tres empanadas" in evento_lugar(ev).casefold()
            )
            and str(ev.get("fecha", ""))[:10] == fecha_fija
        )
    ]
    if tres_empanadas_cerrado(date.fromisoformat(fecha_fija)):
        return sin_duplicado
    return [fijo, *sin_duplicado]


def eventos_para_fichas(eventos: list[dict], referencia: date) -> list[dict]:
    """Los eventos más el show fijo de los viernes, para las páginas de sala y
    de show. Sin esto /en-vivo/stand-up/ y el mapa lo anunciaban y su propia
    página decía "no hay funciones" cuando ninguna fuente lo traía. Si una
    fuente trae el show de ese viernes, vale el de la fuente (tiene afiche).
    En un receso se anuncia el primer viernes en que vuelven."""
    while tres_empanadas_cerrado(referencia + timedelta(days=(4 - referencia.weekday()) % 7)):
        referencia += timedelta(days=7)
    con_fijo = agregar_evento_fijo_stand_up(eventos, referencia)
    if len(con_fijo) <= len(eventos):
        return eventos
    fijo = {k: v for k, v in con_fijo[0].items() if k != "destacado"}
    return [*eventos, fijo]


def _obra_slug_base(ev: dict) -> str:
    """Slug que sale del título tal cual, sin unificar variantes."""
    if ev.get("categoria") == "cine" or not ev.get("fecha"):
        return ""
    titulo = evento_titulo(ev)
    if titulo == "Sin título":
        return ""
    slug = venue_slug(titulo)[:70].strip("-")
    if len(slug.replace("-", "")) < 4:
        return ""
    return slug


# Variantes de un mismo show: {slug_largo: slug_principal}. Se calcula una vez
# por corrida (calcular_alias_obras) antes de renderizar nada, así las tarjetas
# de las ediciones enlazan siempre a la misma página.
_ALIAS_OBRA: dict[str, str] = {}

# Un slug principal necesita este largo (sin guiones) para absorber variantes:
# evita juntar "la-k" con "la-konga" aunque compartan el comienzo.
_MIN_LARGO_SLUG_PRINCIPAL = 6


def obra_slug(ev: dict) -> str:
    """Slug de la página propia de una obra/show: /en-vivo/obra/<slug>/.

    Se arma solo con el título, así la misma obra en dos salas (o en varias
    fechas) comparte una página. Si el título es una variante de otro show de
    la misma sala ("Elena Roger" y "Elena Roger en concierto"), las dos usan
    la página del más corto. Devuelve '' si el evento no merece página
    (cine, sin fecha o título demasiado pobre para posicionar).
    """
    base = _obra_slug_base(ev)
    return _ALIAS_OBRA.get(base, base)


def _clave_sala_obra(ev: dict) -> str:
    """Identidad de la sala de un evento: la del catálogo si la hay, y si no
    el texto del lugar normalizado."""
    lugar = evento_lugar(ev)
    vc = venue_canonico(lugar)
    return vc["slug"] if vc else venue_slug(lugar)


def calcular_alias_obras(eventos: list[dict]) -> dict[str, str]:
    """{slug_variante: slug_principal} para obras que son el mismo show.

    Dos páginas de obra son el mismo show si el slug de una empieza con el de
    la otra ("emanero" / "emanero-todo-por-un-beso") Y comparten sala. Cada
    fuente agrega un subtítulo distinto al mismo espectáculo, y dos páginas
    para lo mismo se hacen competencia entre sí en Google. Gana el slug más
    corto: es el que la gente escribe al buscar.
    """
    claves: dict[str, set] = {}
    for ev in eventos:
        base = _obra_slug_base(ev)
        if base:
            claves.setdefault(base, set()).add(_clave_sala_obra(ev))
    alias: dict[str, str] = {}
    slugs = sorted(claves, key=lambda x: (len(x), x))
    for i, largo in enumerate(slugs):
        for corto in slugs[:i]:
            if (len(corto.replace("-", "")) >= _MIN_LARGO_SLUG_PRINCIPAL
                    and largo.startswith(corto + "-")
                    and claves[corto] & claves[largo]):
                # Si el corto ya es variante de otro, se sigue hasta el principal.
                alias[largo] = alias.get(corto, corto)
                break
    return alias


# Slugs que nombran un tipo de evento y no un show: "la-fiesta" no es la
# principal de "la-fiesta-judia-klezmer...".
_PALABRAS_GENERICAS_OBRA = {
    "la", "el", "los", "las", "un", "una", "de", "del", "y", "en",
    "fiesta", "festival", "concierto", "show", "tributo", "gala", "noche",
    "homenaje", "recital", "taller", "obra", "teatro", "milonga", "pena",
    "feria", "muestra", "stand", "up", "standup", "humor", "musica", "danza",
}


def principal_existente(slug: str, existentes: set[str]) -> str:
    """Para una obra que ya no tiene funciones: si hay otra página cuyo slug
    es el comienzo de éste ("emanero" para "emanero-todo-por-un-beso"), esa es
    la principal. El alias de calcular_alias_obras dura solo mientras las dos
    variantes están en cartelera; cuando el show termina, las dos quedaban
    como páginas sueltas compitiendo entre sí. Devuelve '' si no hay."""
    candidatos = [
        s for s in existentes
        if s != slug and len(s.replace("-", "")) >= _MIN_LARGO_SLUG_PRINCIPAL
        and slug.startswith(s + "-")
        and not set(s.split("-")) <= _PALABRAS_GENERICAS_OBRA
    ]
    return min(candidatos, key=len) if candidatos else ""


def _texto_busqueda(*partes: str) -> str:
    """Texto en minúsculas y sin acentos para el buscador de la cartelera."""
    import unicodedata
    t = " ".join(p for p in partes if p).casefold()
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


_DISPONIBILIDAD_SCHEMA = {
    "disponible": "https://schema.org/InStock",
    "pocas": "https://schema.org/LimitedAvailability",
    "agotado": "https://schema.org/SoldOut",
    "preventa": "https://schema.org/PreSale",
}


def _precio(ev: dict) -> float | None:
    """Precio de la entrada si la fuente lo trajo (Teatro Cerca, Livepass,
    Plateauno). None si no hay dato: nunca se inventa."""
    p = ev.get("precio")
    if isinstance(p, bool) or not isinstance(p, (int, float)) or p < 0:
        return None
    return p


# Gratis / a la gorra: solo lo que lo dice con todas las letras (título,
# sinopsis o el texto de precio de la fuente). Que falten algunos no importa;
# que aparezca como gratis uno que no lo es, sí. Lo usa también el mapa.
_GRATIS = re.compile(r'\b(gratis|gratuit[oa]s?|entrada (libre|liberada)|sin costo|no arancelad[oa]s?)\b')
_GORRA = re.compile(r'\ba la gorra\b')


def modo_gratis(ev: dict) -> str:
    """'gorra', 'gratis' o '' según el texto del evento (o un precio 0 de la fuente)."""
    texto = _normalizar(' '.join(str(ev.get(k) or '') for k in
                                 ('titulo', 'title', 'sinopsis', 'descripcion', 'precio_texto')))
    if _GORRA.search(texto):
        return 'gorra'
    if _GRATIS.search(texto) or _precio(ev) == 0:
        return 'gratis'
    return ''


def tipo_precio(ev: dict) -> str:
    """'gorra', 'gratis', 'pago' o '' (sin dato). Nunca se asume gratis."""
    return modo_gratis(ev) or ('pago' if _precio(ev) else '')


def texto_precio(ev: dict) -> str:
    """'$30.000', 'Gratis', 'A la gorra' o 'Agotado' para la tarjeta; '' si no hay dato."""
    if ev.get("disponibilidad") == "agotado":
        return "Agotado"
    modo = modo_gratis(ev)
    if modo == "gorra":
        return "A la gorra"
    if modo == "gratis":
        return "Gratis"
    p = _precio(ev)
    if p is None:
        return ""
    moneda = str(ev.get("moneda") or "ARS").upper()
    signo = "$" if moneda == "ARS" else f"{moneda} "
    return signo + f"{p:,.0f}".replace(",", ".")


def elenco(ev: dict, maximo: int = 8) -> list[str]:
    nombres = ev.get("elenco") or []
    if not isinstance(nombres, list):
        return []
    return [str(n).strip() for n in nombres if str(n).strip()][:maximo]


def aviso_horario(ev: dict) -> str:
    """'Horario a confirmar: otra fuente dice 20:00' si las fuentes no
    coincidieron en la hora (movete-scraper, horarios_en_conflicto). Se
    publica una sola función y se avisa; '' si no hay duda."""
    horas = sorted({str(d.get("hora") or "") for d in ev.get("horario_en_duda") or []} - {""})
    if not horas:
        return ""
    return ("Horario a confirmar: otra fuente dice " + " o ".join(horas)
            + ". Chequealo con la sala.")


# Fuentes que son boleterías: su link lleva a comprar.
_FUENTES_BOLETERIA = {"livepass", "passline", "plateauno", "teatrocerca"}
# Además de las boleterías, salas cuya web propia vende o reserva.
_FUENTES_CON_VENTA = _FUENTES_BOLETERIA | {"alternativa", "teatro_metro", "coliseo", "opera"}
CONTACTO_ERRORES = "tresempanadascomedia@gmail.com"


def limpiar_direccion(direccion: str) -> str:
    """Saca la ciudad repetida ("..., La Plata, La Plata") y la que las
    fuentes le agregan a Berisso y Ensenada, que son otros municipios."""
    d = re.sub(r"((?:^|,\s*)La Plata)(?:\s*,\s*La Plata)+$", r"\1", str(direccion or "").strip())
    return re.sub(r"(,\s*(?:Berisso|Ensenada))\s*,\s*La Plata$", r"\1", d)


def texto_link_tarjeta(ev: dict) -> str:
    """'Entradas y más info' solo si hay algo que comprar o reservar: precio
    informado, o una fuente que vende. Una feria gratis dice 'Más info'."""
    if modo_gratis(ev):
        return "Más info"
    if (_precio(ev) or 0) > 0 or ev.get("fuente") in _FUENTES_CON_VENTA:
        return "Entradas y más info"
    return "Más info"


def texto_accion(ev: dict) -> str:
    """Qué hace el botón de la ficha, según adónde lleva el link."""
    url = str(evento_url(ev) or "").lower()
    if "wa.me/" in url or "whatsapp" in url:
        return "Reservar por WhatsApp"
    if "instagram.com" in url:
        return "Consultar en Instagram"
    if ev.get("disponibilidad") == "agotado":
        return "Ver disponibilidad"
    if ev.get("fuente") in _FUENTES_BOLETERIA:
        return "Comprar entradas"
    if ev.get("fuente") == "alternativa":
        return "Entradas en Alternativa Teatral"
    return "Más información"


def resumen_obra(titulo: str, eventos_obra: list[dict]) -> str:
    """Cuando la fuente no trae sinopsis: dos líneas armadas solo con lo que
    se sabe (rubro, sala, fechas, precio). Nada inventado."""
    if not eventos_obra:
        return ""
    cat = eventos_obra[0].get("categoria", "otros")
    salas = sorted({venue_info(evento_lugar(e))["nombre"] for e in eventos_obra} - {""})
    fechas = []
    for e in sorted(eventos_obra, key=lambda e: e.get("fecha", "")):
        try:
            f = parse_fecha(e["fecha"])
        except Exception:
            continue
        txt = f"{_DIAS_SEMANA[f.weekday()]} {f.day}/{f.month} a las {f.strftime('%H:%M')}"
        if es_trasnoche(e["fecha"]):
            txt = texto_trasnoche(e["fecha"]).replace("Noche", "noche", 1)
        if txt not in fechas:
            fechas.append(txt)
    rubro = "Actividad cultural" if cat == "otros" else cat_label(cat)
    partes = [f"{rubro} en La Plata"
              + (f", en {' y '.join(salas[:2])}" if salas else "") + "."]
    if fechas:
        mas = f" y {len(fechas) - 3} más" if len(fechas) > 3 else ""
        partes.append(("Función: " if len(fechas) == 1 else "Funciones: ")
                      + ", ".join(fechas[:3]) + mas + ".")
    precio = next((texto_precio(e) for e in eventos_obra if texto_precio(e)), "")
    if precio == "Gratis":
        partes.append("Entrada gratuita.")
    elif precio == "A la gorra":
        partes.append("A la gorra.")
    elif precio and precio != "Agotado":
        partes.append(f"Entradas desde {precio}.")
    return " ".join(partes)


def link_avisar_error(titulo: str, page_url: str, hoy: date | None = None) -> str:
    """Pie de la ficha: fecha en que se revisaron los datos, avisar un error
    y sumar un evento (formulario /sumar/).

    La fecha es la de la pasada que generó la página: cada pasada vuelve a
    leer las fuentes. _huella() la ignora para que el lastmod del sitemap
    siga marcando solo cambios reales."""
    asunto = quote_plus(f"Error en MoVeTe: {titulo}").replace("+", "%20")
    cuerpo = quote_plus(f"Hola, en {page_url} hay algo para corregir: ").replace("+", "%20")
    h = hoy or hoy_argentina()
    revisado = f"{_DIAS_SEMANA[h.weekday()]} {h.day}/{h.month}/{h.year}"
    return (f'<p class="obra-actualizado" style="font-size:.9em;opacity:.85;margin:18px 0 0">'
            f'Datos revisados el <time datetime="{h.isoformat()}">{revisado}</time>.</p>'
            f'<p class="obra-error" style="font-size:.9em;opacity:.85;margin:6px 0 0">'
            f'¿Algún dato está mal? <a href="mailto:{CONTACTO_ERRORES}?subject={asunto}&amp;body={cuerpo}">'
            f'Avisar un error</a> · ¿Organizás algo? <a href="/sumar/">Sumá tu evento</a></p>')


def render_evento(ev: dict, link_obra: bool = True, vidriera: bool = False) -> str:
    """vidriera=True: copia de una tarjeta que ya está en la lista por día
    (Antihéroes). Sale sin data-dia para que el buscador no la cuente dos
    veces ni la filtre; conserva data-inicio para Agendar/Plan."""
    f = parse_fecha(ev["fecha"])
    trasnoche = es_trasnoche(ev["fecha"])
    dia = dia_de_salida(ev["fecha"])
    cat = ev.get("categoria", "otros")
    titulo = esc(evento_titulo(ev))
    datos_lugar = venue_info(evento_lugar(ev))
    lugar = esc(datos_lugar["nombre"])
    direccion = str(datos_lugar["direccion"] or ev.get("direccion") or "").strip()
    direccion = limpiar_direccion(direccion)
    hora = texto_trasnoche(ev["fecha"]) if trasnoche else f"{f.strftime('%H:%M')} hs"
    url = esc(evento_url(ev))
    # Si la sala esta en el catalogo, su nombre linkea a su pagina propia.
    vc = venue_canonico(evento_lugar(ev))
    lugar_html = f'<a href="/en-vivo/sala/{vc["slug"]}/">{lugar}</a>' if vc else lugar
    precio_txt = texto_precio(ev)
    if not precio_txt and not link_obra:
        # En la página de la obra se dice explícitamente; en la cartelera
        # repetirlo en casi todas las tarjetas sería ruido.
        precio_txt = "Precio no informado"
    precio_html = f'<span class="event-precio" style="font-weight:600">{esc(precio_txt)}</span>' if precio_txt else ""
    meta = " · ".join(p for p in [hora, lugar_html, precio_html] if p.strip())
    # El título lleva a la página propia de la obra (enlazado interno: es lo
    # que hace que Google la encuentre y la posicione). La web externa de
    # entradas queda como link aparte.
    oslug = obra_slug(ev) if link_obra else ""
    if oslug:
        titulo_html = f'<a href="/en-vivo/obra/{oslug}/">{titulo}</a>'
    elif url:
        titulo_html = f'<a href="{url}" target="_blank" rel="noopener">{titulo}</a>'
    else:
        titulo_html = titulo
    ticket_html = ""
    if url and (oslug or not link_obra):
        accion = texto_accion(ev) if not link_obra else texto_link_tarjeta(ev)
        ticket_html = (f'\n      <p class="event-ticket"><a class="card-link" href="{url}" '
                       f'target="_blank" rel="noopener">{esc(accion)} →</a></p>')
    # El elenco va solo en la página de la obra (link_obra=False): en la
    # cartelera alargaría cada tarjeta. Es lo que se muestra del performer del
    # JSON-LD, que Google pide visible en la página.
    nombres = elenco(ev) if not link_obra else []
    elenco_html = ((f'\n      <p class="event-elenco" style="font-size:.88em;opacity:.8;margin:.2em 0 0">'
                    f'Con {esc(", ".join(nombres))}</p>')
                   if nombres else "")
    duda = aviso_horario(ev)
    duda_html = (f'\n      <p class="event-duda" style="font-size:.88em;margin:.2em 0 0">⚠ {esc(duda)}</p>'
                 if duda else "")
    mapa_html = ""
    if direccion:
        maps_url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(direccion)}"
        mapa_html = f"""
      <a class="map-link event-map-link" href="{esc(maps_url)}" target="_blank" rel="noopener"
         aria-label="Cómo llegar a {lugar} en Google Maps">
        <img class="map-icon" src="/assets/icons/google-maps.svg" alt="">
        <span class="map-copy">
          <span class="map-label">Cómo llegar</span>
          <span class="map-address">{esc(direccion)}</span>
        </span>
      </a>"""

    # Imagen del evento (si la fuente la trajo). Si falla al cargar, el propio
    # onerror saca el bloque y la tarjeta queda de texto, sin imagen rota.
    imagen = str(ev.get("imagen") or "").strip()
    media_html = ""
    if imagen:
        media_html = f"""
      <div class="event-card-media">
        <img src="{esc(imagen)}" alt="Afiche de {titulo}" loading="lazy" decoding="async"
             onerror="this.style.visibility='hidden'">
      </div>"""

    return f"""
    <article class="event-card{' has-media' if imagen else ''}{' es-vidriera' if vidriera else ''}" data-category="{esc(cat)}"
             {'' if vidriera else 'data-dia="' + dia.isoformat() + '" '}data-precio="{tipo_precio(ev)}"{' data-under="1"' if es_under(ev) else ''} data-franja="{'tarde' if f.hour < 19 and not trasnoche else 'noche'}"
             data-texto="{esc(_texto_busqueda(evento_titulo(ev), datos_lugar['nombre'], cat_label(cat)))}"
             data-titulo="{titulo}" data-inicio="{f.strftime('%Y-%m-%dT%H:%M')}" data-lugar="{lugar}"
             data-direccion="{esc(direccion)}" data-link="{esc(('https://movete.info/en-vivo/obra/' + oslug + '/') if oslug else evento_url(ev))}">
      {media_html}
      <div class="event-card-topline">
        <p class="event-date">{dia.day} {MESES_ABR[dia.month]}</p>
        <p class="pill">{esc(cat_label(cat))}</p>
      </div>
      <h3>{titulo_html}</h3>
      <p class="event-meta">{meta}</p>{duda_html}{elenco_html}{ticket_html}
      {mapa_html}
    </article>
    """


def render_esta_semana(eventos_semana: list[dict]) -> str:
    por_dia: dict[date, list[dict]] = defaultdict(list)

    for ev in eventos_semana:
        try:
            por_dia[dia_de_salida(ev["fecha"])].append(ev)
        except Exception:
            continue

    if not por_dia:
        return '<p class="empty">No hay eventos cargados para esta semana todavía.</p>'

    bloques = []

    dias_ordenados = sorted(
        por_dia,
        key=lambda dia: (
            0 if any(ev.get("destacado") for ev in por_dia[dia]) else 1,
            dia,
        ),
    )

    for dia in dias_ordenados:
        filas = "\n".join(
            render_evento(ev)
            for ev in sorted(
                por_dia[dia],
                key=lambda e: (0 if e.get("destacado") else 1, e.get("fecha", "")),
            )
        )
        bloques.append(
            f"""
            <section class="day-block" data-filter-section>
              <h2>{esc(etiqueta_dia(dia))}</h2>
              <div class="grid cards">{filas}</div>
            </section>
            """
        )

    cats = sorted({ev.get("categoria", "otros") for ev in eventos_semana}, key=cat_label)
    hay_gratis = any(modo_gratis(ev) for ev in eventos_semana)
    return render_buscador(cats, hay_gratis) + "\n".join(bloques) + _SCRIPT_BUSCADOR


_ESTILO_BUSCADOR = """
<style>
  .buscador { scroll-margin-top: 120px; display: grid; gap: 10px; margin: 8px 0 22px; padding-bottom: 14px; border-bottom: 1px solid var(--line-strong); }
  .buscador input[type=search] { width: 100%; font: inherit; font-size: 1rem; padding: 11px 14px;
    border: 1px solid var(--line-strong); border-radius: 12px; background: var(--paper); color: var(--ink); }
  .buscador-fila { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .buscador-fila button, .buscador-fila select { font: inherit; font-size: .88rem; padding: 6px 12px;
    border-radius: 999px; border: 1px solid var(--line-strong); background: transparent; color: var(--ink); cursor: pointer; }
  .buscador-fila button[aria-pressed=true] { background: var(--ink); color: var(--paper); border-color: var(--ink); }
  .buscador-cuenta { margin: 0; font-size: .85rem; color: var(--muted); }
  .buscador-mas { margin: 0 0 28px; }
  .buscador-mas h2 { font-size: 1.15rem; margin: 18px 0 6px; }
  .buscador-mas ul { list-style: none; margin: 0; padding: 0; }
  .buscador-mas li { padding: 10px 0; border-bottom: 1px solid var(--line-strong); line-height: 1.4; }
  .buscador-mas li a { font-weight: 600; }
  .buscador-mas small { display: block; color: var(--muted); font-size: .88rem; }
  [data-sin-resultados] button { font: inherit; margin-left: 4px; padding: 4px 12px; border-radius: 999px;
    border: 1px solid var(--line-strong); background: transparent; color: var(--ink); cursor: pointer; }
  .buscador-cuenta button { font: inherit; background: none; border: 0; padding: 0; color: inherit; text-decoration: underline; cursor: pointer; }
</style>"""


def render_buscador(cats: list[str], hay_gratis: bool = False) -> str:
    """Buscador y filtros combinables (día, horario, categoría) arriba de la
    cartelera. Todo en el navegador: filtra las tarjetas que ya están en la
    página. El estado va en la URL (?q=&dia=&franja=&cat=) para poder
    compartir una búsqueda."""
    opciones = "".join(f'<option value="{esc(c)}">{esc(cat_label(c))}</option>' for c in cats)
    select = (f'<select data-f="cat" aria-label="Categoría"><option value="">Todas las categorías</option>'
              f'{opciones}</select>') if len(cats) > 1 else ""
    # Solo si esta semana hay alguno confirmado: un filtro que siempre da
    # vacío no sirve.
    gratis = ("""
      <div class="buscador-fila" data-grupo="precio" aria-label="Precio">
        <button type="button" data-v="" aria-pressed="true">Cualquier precio</button>
        <button type="button" data-v="gratis" aria-pressed="false">Gratis y a la gorra</button>
      </div>""" if hay_gratis else "")
    return _ESTILO_BUSCADOR + f"""
    <div class="buscador" role="search">
      <input type="search" data-f="q" placeholder="Buscá artista, obra o sala" aria-label="Buscar en la cartelera" autocomplete="off">
      <div class="buscador-fila" data-grupo="dia" aria-label="Día">
        <button type="button" data-v="" aria-pressed="true">Toda la semana</button>
        <button type="button" data-v="hoy" aria-pressed="false">Hoy</button>
        <button type="button" data-v="manana" aria-pressed="false">Mañana</button>
        <button type="button" data-v="finde" aria-pressed="false">Finde</button>
      </div>
      <div class="buscador-fila" data-grupo="franja" aria-label="Horario">
        <button type="button" data-v="" aria-pressed="true">Todo el día</button>
        <button type="button" data-v="tarde" aria-pressed="false">Tarde</button>
        <button type="button" data-v="noche" aria-pressed="false">Noche</button>
        {select}
      </div>{gratis}
      <p class="buscador-cuenta" aria-live="polite"></p>
    </div>
    <p class="empty" data-sin-resultados style="display:none">No hay nada con esos filtros.
      <button type="button" data-limpiar>Ver toda la semana</button></p>
    <div class="buscador-mas" data-buscador-mas aria-live="polite" hidden></div>"""


_SCRIPT_BUSCADOR = """
<script>
(function () {
  var raiz = document.getElementById("esta-semana") || document;
  var barra = raiz.querySelector(".buscador");
  if (!barra) return;
  var tarjetas = Array.prototype.slice.call(raiz.querySelectorAll(".event-card[data-dia]"));
  var secciones = raiz.querySelectorAll(".day-block");
  var input = barra.querySelector('[data-f="q"]');
  var select = barra.querySelector('[data-f="cat"]');
  var cuenta = barra.querySelector(".buscador-cuenta");
  var vacio = raiz.querySelector("[data-sin-resultados]");
  var mas = raiz.querySelector("[data-buscador-mas]");
  var estado = { q: "", dia: "", franja: "", cat: "", precio: "" };

  // Salas y funciones que no están en esta página (de acá a varios meses):
  // salen de /widget/eventos.json, que se baja recién con la primera búsqueda.
  var agenda = null;
  function pedirAgenda() {
    if (!agenda) {
      agenda = fetch("/widget/eventos.json").then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
    }
    return agenda;
  }
  function nodo(tipo, texto) { var e = document.createElement(tipo); if (texto) e.textContent = texto; return e; }
  function fechaCorta(f) {
    // Hasta las 6 de la mañana es la noche del día anterior, como en las tarjetas.
    var d = new Date(f + ":00"), trasnoche = d.getHours() < 6;
    if (trasnoche) d.setDate(d.getDate() - 1);
    var dia = d.toLocaleDateString("es-AR", { weekday: "short" }) + " " + d.getDate() + "/" + (d.getMonth() + 1);
    return trasnoche ? "Noche del " + dia : dia + ", " + f.slice(11) + " hs";
  }
  function bloque(titulo, filas) {
    if (!filas.length) return;
    var ul = nodo("ul");
    filas.forEach(function (x) {
      var li = nodo("li"), a = nodo("a", x.t);
      a.href = x.u; li.appendChild(a);
      if (x.d) li.appendChild(nodo("small", x.d));
      ul.appendChild(li);
    });
    mas.appendChild(nodo("h2", titulo)); mas.appendChild(ul);
  }
  function buscarMas(n) {
    if (!mas) return;
    var q = estado.q.trim();
    if (q.length < 3 || estado.dia || estado.franja || estado.precio) { mas.hidden = true; return; }
    pedirAgenda().then(function (datos) {
      if (!datos || estado.q.trim() !== q) return;
      var palabras = sinAcentos(q).split(/\\s+/).filter(Boolean);
      var coincide = function (t) { t = sinAcentos(t); return palabras.every(function (p) { return t.indexOf(p) !== -1; }); };
      var enPagina = {};
      tarjetas.forEach(function (t) { enPagina[(t.getAttribute("data-link") || "").replace(/^https?:\\/\\/[^/]+/, "") + t.getAttribute("data-inicio")] = 1; });
      var ahora = new Date(Date.now() - 6 * 36e5).toLocaleString("sv-SE", { timeZone: "America/Argentina/Buenos_Aires" }).slice(0, 16).replace(" ", "T");
      var funciones = datos.eventos.filter(function (e) {
        return e.f >= ahora && !enPagina[e.u + e.f] && (!estado.cat || e.c === estado.cat) && coincide(e.t + " " + e.s);
      });
      var salas = estado.cat ? [] : (datos.directorio || datos.salas || []).filter(function (s) { return coincide(s.nombre); });
      mas.textContent = "";
      bloque(funciones.length === 1 ? "Otra fecha en agenda" : "Más fechas en agenda", funciones.slice(0, 12).map(function (e) {
        return { t: e.t, u: e.u, d: fechaCorta(e.f) + " · " + e.s };
      }));
      bloque(salas.length === 1 ? "Sala" : "Salas", salas.slice(0, 6).map(function (s) {
        return { t: s.nombre, u: "/en-vivo/sala/" + s.slug + "/", d: s.direccion || "" };
      }));
      mas.hidden = !mas.firstChild;
      if (!mas.hidden && !n) {
        vacio.style.display = "none";
        cuenta.firstChild.textContent = "Nada en los próximos días, pero encontramos esto · ";
      }
    });
  }

  function sinAcentos(t) { return t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  function iso(d) { return d.toLocaleDateString("en-CA", { timeZone: "America/Argentina/Buenos_Aires" }); }
  var hoy = iso(new Date());
  var manana = iso(new Date(Date.now() + 864e5));
  // El finde es el proximo bloque viernes-domingo (o el que esta en curso):
  // con la ventana de 7 dias, un domingo tambien entra el viernes siguiente
  // y no tiene que mezclarse con hoy.
  var wHoy = new Date(hoy + "T12:00:00").getDay();
  function masDias(n) { var d = new Date(hoy + "T12:00:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }
  var findeIni = (wHoy === 6 || wHoy === 0) ? hoy : masDias((5 - wHoy + 7) % 7);
  var findeFin = masDias((7 - wHoy) % 7);
  function esFinde(dia) { return dia >= findeIni && dia <= findeFin; }

  function aplicar() {
    var palabras = sinAcentos(estado.q).split(/\\s+/).filter(Boolean);
    var n = 0;
    tarjetas.forEach(function (t) {
      var d = t.getAttribute("data-dia");
      var ok = (!estado.cat || t.getAttribute("data-category") === estado.cat)
        && (!estado.franja || t.getAttribute("data-franja") === estado.franja)
        && (!estado.precio || /^(gratis|gorra)$/.test(t.getAttribute("data-precio") || ""))
        && (!estado.dia || (estado.dia === "hoy" ? d === hoy : estado.dia === "manana" ? d === manana : esFinde(d) && d >= hoy))
        && palabras.every(function (p) { return (t.getAttribute("data-texto") || "").indexOf(p) !== -1; });
      t.style.display = ok ? "" : "none";
      if (ok) n++;
    });
    Array.prototype.forEach.call(secciones, function (s) {
      var alguna = Array.prototype.some.call(s.querySelectorAll(".event-card[data-dia]"), function (t) { return t.style.display !== "none"; });
      s.style.display = alguna ? "" : "none";
    });
    var filtrando = estado.q || estado.dia || estado.franja || estado.cat || estado.precio;
    cuenta.innerHTML = filtrando ? n + (n === 1 ? " evento" : " eventos") + ' · <button type="button" data-limpiar>limpiar filtros</button>' : tarjetas.length + " eventos esta semana";
    vacio.style.display = n ? "none" : "";
    buscarMas(n);
    barra.querySelectorAll("[data-grupo]").forEach(function (g) {
      g.querySelectorAll("button").forEach(function (b) {
        b.setAttribute("aria-pressed", b.getAttribute("data-v") === estado[g.getAttribute("data-grupo")] ? "true" : "false");
      });
    });
    try {
      var u = new URL(location.href);
      ["q", "dia", "franja", "cat", "precio"].forEach(function (k) { if (estado[k]) u.searchParams.set(k, estado[k]); else u.searchParams.delete(k); });
      history.replaceState(null, "", u);
    } catch (e) {}
  }

  function limpiar() { estado = { q: "", dia: "", franja: "", cat: "", precio: "" }; input.value = ""; if (select) select.value = ""; aplicar(); }

  try {
    var p = new URL(location.href).searchParams;
    ["q", "dia", "franja", "cat", "precio"].forEach(function (k) { estado[k] = p.get(k) || ""; });
    input.value = estado.q; if (select) select.value = estado.cat;
  } catch (e) {}

  var espera;
  input.addEventListener("input", function () { clearTimeout(espera); espera = setTimeout(function () { estado.q = input.value; aplicar(); }, 120); });
  if (select) select.addEventListener("change", function () { estado.cat = select.value; aplicar(); });
  barra.querySelectorAll("[data-grupo]").forEach(function (g) {
    g.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-v]"); if (!b) return;
      estado[g.getAttribute("data-grupo")] = b.getAttribute("data-v"); aplicar();
    });
  });
  raiz.addEventListener("click", function (e) { if (e.target.closest("[data-limpiar]")) limpiar(); });
  aplicar();
  // Quien llega con una búsqueda hecha (desde la portada o un link) va directo
  // al buscador con sus resultados, sin pasar por el encabezado.
  if (estado.q && !location.hash) {
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    barra.scrollIntoView({ block: "start" });
  }
})();
</script>"""


def render_lo_que_se_viene(eventos: list[dict], jueves: date) -> str:
    futuros = []
    vistos = set()

    for ev in eventos:
        fecha = ev.get("fecha", "")
        if not fecha or en_esta_semana(fecha, jueves):
            continue
        if dia_de_salida(fecha) < jueves:  # la trasnoche de anoche ya pasó
            continue

        vm = venue_masivo(evento_lugar(ev))
        if not vm:
            continue

        clave = (evento_titulo(ev).lower().strip(), fecha[:10])
        if clave in vistos:
            continue

        vistos.add(clave)
        futuros.append((ev, vm))

    if not futuros:
        return '<p class="empty">Sin grandes eventos anunciados por ahora.</p>'

    futuros.sort(key=lambda x: x[0].get("fecha", ""))

    cards = []
    for ev, (_clave_venue, nombre_venue) in futuros[:16]:
        f = parse_fecha(ev["fecha"])
        cat = ev.get("categoria", "otros")
        url = esc(evento_url(ev))
        titulo = esc(evento_titulo(ev))
        oslug = obra_slug(ev)
        if oslug:
            titulo_html = f'<a href="/en-vivo/obra/{oslug}/">{titulo}</a>'
        elif url:
            titulo_html = f'<a href="{url}" target="_blank" rel="noopener">{titulo}</a>'
        else:
            titulo_html = titulo
        cards.append(
            f"""
            <article class="event-card future" data-category="{esc(cat)}" data-titulo="{titulo}" data-lugar="{esc(nombre_venue)}">
              <div class="event-card-topline">
                <p class="event-date">{f.day} {MESES_ABR[f.month]}</p>
                <p class="pill">{esc(cat_label(cat))}</p>
              </div>
              <h3>{titulo_html}</h3>
              <p class="event-meta"><a href="/en-vivo/sala/{venue_slug(nombre_venue)}/">{esc(nombre_venue)}</a></p>
            </article>
            """
        )

    return f'<div class="grid cards">{"".join(cards)}</div>'


def categorias_presentes(eventos_semana: list[dict]) -> list[str]:
    cats: list[str] = []
    for ev in eventos_semana:
        c = ev.get("categoria", "otros")
        if c not in cats:
            cats.append(c)
    prioridad = {cat: i for i, cat in enumerate(CATEGORY_ORDER)}
    return sorted(cats, key=lambda cat: (prioridad.get(cat, len(prioridad)), cat_label(cat)))


def cargar_eventos(path: str | Path) -> tuple[list[dict], str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data, ""
    return data.get("eventos", []), data.get("generado", "")


def contar_categorias_semana(eventos: list[dict], jueves: date) -> dict:
    """Cuenta eventos por categoría dentro de la semana de la edición."""
    cuenta: dict[str, int] = {}
    for ev in eventos:
        if en_esta_semana(ev.get("fecha", ""), jueves):
            cat = ev.get("categoria", "otros")
            cuenta[cat] = cuenta.get(cat, 0) + 1
    return cuenta


def elegir_antiheroes(eventos: list[dict], jueves: date, cuentas: dict, n: int = 3) -> list[dict]:
    """Los antihéroes: eventos de las categorías más chicas de la semana
    (1-2 eventos), elegidos al azar. Le damos la vidriera a lo menos masivo."""
    chicas = {c for c, q in cuentas.items() if 0 < q <= 2 and c != "otros"}
    pool = [
        ev for ev in eventos
        if en_esta_semana(ev.get("fecha", ""), jueves)
        and ev.get("categoria", "otros") in chicas
    ]
    if not pool:
        return []
    rng = random.Random("antiheroes-" + jueves.isoformat())
    rng.shuffle(pool)
    return pool[:n]


def render_antiheroes(eventos_ah: list[dict]) -> str:
    """Lista corta, no tarjetas: los antihéroes ya están en la lista por
    día, y repetir la tarjeta entera se leía como un evento duplicado
    (22/12/2026). Cada ítem lleva a la ficha de la obra."""
    if not eventos_ah:
        return ""
    items = []
    for ev in eventos_ah:
        f = parse_fecha(ev["fecha"])
        titulo = esc(evento_titulo(ev))
        oslug = obra_slug(ev)
        href = f"/en-vivo/obra/{oslug}/" if oslug else evento_url(ev)
        enlace = f'<a href="{esc(href)}">{titulo}</a>' if href else titulo
        lugar = esc(venue_info(evento_lugar(ev))["nombre"])
        cuando = f"{_DIAS_SEMANA[f.weekday()]} {f.day}/{f.month} · {f.strftime('%H:%M')} hs"
        items.append(
            f'<li>{enlace}<span class="antiheroes-cuando">{esc(cat_label(ev.get("categoria", "otros")))}'
            f' · {esc(cuando)} · {lugar}</span></li>'
        )
    return f"""
    <section id="antiheroes" class="section antiheroes" aria-label="Antihéroes de la semana">
      <p class="eyebrow antiheroes-eyebrow">★ Antihéroes de la semana</p>
      <h2>Los que casi nadie mira</h2>
      <p class="antiheroes-sub">Lo más chico y menos masivo de la semana, elegido al azar. Bancá la escena. 💛</p>
      <ul class="antiheroes-lista">{"".join(items)}</ul>
    </section>
    """


def category_nav(categoria_activa: str | None = None, cuentas: dict | None = None) -> str:
    """Menú dinámico: solo las categorías con eventos esta semana. Las grandes
    van de botón; las chicas (y 'otros') se agrupan en 'Más'."""
    cuentas = cuentas or {}
    presentes = [c for c in CATEGORY_ORDER if cuentas.get(c, 0) > 0]

    botones = [c for c in presentes if cuentas.get(c, 0) >= 3 and c != "otros"]
    if len(botones) < 3:
        for c in sorted(presentes, key=lambda x: -cuentas.get(x, 0)):
            if c not in botones and c != "otros" and len(botones) < 3:
                botones.append(c)
    botones = [c for c in CATEGORY_ORDER if c in botones]
    en_mas = [c for c in presentes if c not in botones]
    if categoria_activa and categoria_activa not in botones and categoria_activa not in en_mas:
        en_mas.append(categoria_activa)

    def link(c):
        activa = c == categoria_activa
        return '<a class="filter-button{}" href="/en-vivo/{}/"{}>{}</a>'.format(
            " is-active" if activa else "",
            esc(c),
            ' aria-current="page"' if activa else "",
            esc(cat_label(c)),
        )

    links = [
        '<a class="filter-button{}" href="/en-vivo/"{}>Todas</a>'.format(
            " is-active" if categoria_activa is None else "",
            ' aria-current="page"' if categoria_activa is None else "",
        )
    ]
    links += [
        '<a class="filter-button" href="/en-vivo/hoy/">Hoy</a>',
        '<a class="filter-button" href="/en-vivo/fin-de-semana/">Este finde</a>',
    ]
    links += [link(c) for c in botones]
    if en_mas:
        extra_activo = categoria_activa in en_mas
        links.append(
            '<details class="category-more">'
            f'<summary class="filter-button{" is-active" if extra_activo else ""}">Más</summary>'
            f'<div class="category-more-menu">{"".join(link(c) for c in en_mas)}</div>'
            '</details>'
        )
    return "\n".join(links)


def _es_finde(fecha_str, jueves) -> bool:
    """True si el evento cae sábado o domingo."""
    try:
        f = datetime.strptime(str(fecha_str)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return f.weekday() in (5, 6)


def elegir_destacado_under(eventos: list[dict], jueves: date) -> dict | None:
    """Elige AL AZAR (estable por semana) un evento de teatro independiente
    del finde, en sala chica, para darle la vidriera a lo under.

    Filosofía: para el ojo humano, lo chico. Cada semana le toca a uno
    distinto, elegido al azar entre la escena independiente.
    """
    def candidatos(solo_finde: bool, solo_teatro: bool) -> list[dict]:
        out = []
        for ev in eventos:
            fecha = ev.get("fecha", "")
            if not fecha or not en_esta_semana(fecha, jueves):
                continue
            if solo_teatro and ev.get("categoria", "otros") != "teatro":
                continue
            lugar = evento_lugar(ev)
            if venue_masivo(lugar):
                continue  # las salas masivas no son "lo chico"
            if (
                "tres empanadas" in lugar.casefold()
                or "tres empanadas" in evento_titulo(ev).casefold()
            ):
                continue  # el show propio va como promo, no como destacado editorial
            if solo_finde and not _es_finde(fecha, jueves):
                continue
            out.append(ev)
        return out

    pool = (
        candidatos(solo_finde=True, solo_teatro=True)
        or candidatos(solo_finde=False, solo_teatro=True)
        or candidatos(solo_finde=True, solo_teatro=False)
        or candidatos(solo_finde=False, solo_teatro=False)
    )
    if not pool:
        return None
    return random.Random(jueves.isoformat()).choice(pool)


def render_destacado_under(ev: dict | None) -> str:
    if not ev:
        return ""
    f = parse_fecha(ev["fecha"])
    datos = venue_info(evento_lugar(ev))
    lugar = esc(datos["nombre"])
    direccion = str(datos["direccion"] or ev.get("direccion") or "").strip()
    titulo = esc(evento_titulo(ev))
    url = esc(evento_url(ev))
    titulo_html = (
        f'<a href="{url}" target="_blank" rel="noopener">{titulo}</a>' if url else titulo
    )
    hora = f.strftime("%H:%M")
    cuando = f"{etiqueta_dia(f.date())} · {hora} hs"
    mapa = ""
    if direccion:
        maps_url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(direccion)}"
        mapa = (
            f'<a class="map-link" href="{esc(maps_url)}" target="_blank" rel="noopener" '
            f'aria-label="Cómo llegar a {lugar} en Google Maps">'
            '<img class="map-icon" src="/assets/icons/google-maps.svg" alt="">'
            '<span class="map-copy"><span class="map-label">Cómo llegar</span>'
            f'<span class="map-address">{esc(direccion)}</span></span></a>'
        )
    return f"""
    <section class="destacado-under" aria-label="Destacado de la semana">
      <p class="destacado-eyebrow">◆ Destacado de la semana · Teatro independiente</p>
      <article class="destacado-card">
        <p class="destacado-when">{esc(cuando)}</p>
        <h2 class="destacado-title">{titulo_html}</h2>
        <p class="destacado-venue">{lugar}</p>
        {mapa}
      </article>
    </section>
"""


def fecha_schema(f: datetime) -> str:
    """startDate con la zona horaria de La Plata. Sin offset Google tiene que
    adivinarla (y avisa); sin hora conocida va solo la fecha."""
    if f.hour == 0 and f.minute == 0:
        return f.date().isoformat()
    return f.strftime("%Y-%m-%dT%H:%M:00-03:00")


# Subtipos de schema.org/Event por rubro: le dicen al buscador (y a los
# asistentes) si es un recital, una obra o un show de humor. Los rubros
# mezclados (ferias y fiestas, charlas, otros) quedan en "Event" a secas.
_TIPO_EVENTO = {
    "musica": "MusicEvent",
    "teatro": "TheaterEvent",
    "stand-up": "ComedyEvent",
    "humor": "ComedyEvent",
    "impro": "ComedyEvent",
    "danza": "DanceEvent",
    "infantil": "ChildrensEvent",
    "taller": "EducationEvent",
    "a-plasticas": "ExhibitionEvent",
}

# Agendas y redes: su link informa, no vende. En offers.url Google pide una
# página donde se compre o reserve la entrada.
_SIN_VENTA = ("quehaylp.com", "agendalaplata.ar", "enagenda.com.ar", "dondetoca.app",
              "elmundodeberisso.com.ar", "buenosaires.tur.ar", "instagram.com", "facebook.com")


def _link_de_venta(ev: dict) -> str:
    """El link del evento si lleva a comprar o reservar; '' si es una agenda."""
    url = evento_url(ev)
    host = (urlparse(url).hostname or "").casefold()
    if not host or any(host == d or host.endswith("." + d) for d in _SIN_VENTA):
        return ""
    return url


def _es_evento_ld(item) -> bool:
    return isinstance(item, dict) and str(item.get("@type", "")).endswith("Event")


def tipo_sala_schema(nombre: str) -> str:
    """Tipo de schema.org de una sala, solo cuando el nombre lo dice."""
    n = str(nombre or "").casefold()
    if n == "tres empanadas comedia":
        return "ComedyClub"
    if n.startswith(("teatro ", "el teatro ")):
        return "PerformingArtsTheater"
    if n.startswith("museo "):
        return "Museum"
    if n.startswith("estadio "):
        return "StadiumOrArena"
    return "Place"


def campos_extra_schema(ev: dict, sala: str, con_elenco: bool = False) -> dict:
    """Campos que Google recomienda para la ficha de evento en el buscador:
    url (la página del show en MoVeTe), offers (precio y link a las entradas),
    organizer (la sala), description, image, y precio, disponibilidad y
    elenco cuando la fuente los publica (si no, no se inventan)."""
    extra: dict = {}
    titulo = evento_titulo(ev)
    oslug = obra_slug(ev)
    if oslug:
        extra["url"] = f"https://movete.info/en-vivo/obra/{_ALIAS_OBRA.get(oslug, oslug)}/"
    entradas = evento_url(ev)
    oferta: dict = {"@type": "Offer"}
    if entradas:
        extra.setdefault("url", entradas)
    if _link_de_venta(ev):
        oferta["url"] = entradas
    precio = _precio(ev)
    if precio is not None:
        oferta["price"] = precio
        oferta["priceCurrency"] = str(ev.get("moneda") or "ARS").upper()
        if precio == 0:
            extra["isAccessibleForFree"] = True
    disp = _DISPONIBILIDAD_SCHEMA.get(str(ev.get("disponibilidad") or ""))
    if disp:
        oferta["availability"] = disp
    if len(oferta) > 1:
        extra["offers"] = oferta
    # El elenco solo se ve en la página de la obra: ahí va también al schema.
    nombres = elenco(ev) if con_elenco else []
    if nombres:
        extra["performer"] = [{"@type": "Person", "name": n} for n in nombres]
    imagen = str(ev.get("imagen_grande") or ev.get("imagen") or "").strip()
    if imagen:
        extra["image"] = imagen
    if sala:
        org = {"@type": "Organization", "name": sala}
        vc = venue_canonico(evento_lugar(ev))
        if vc:
            org["url"] = f"https://movete.info/en-vivo/sala/{vc['slug']}/"
        # Sin página de sala no va url: el link de entradas es de la agenda o
        # la boletería, no de la sala. Search Console lo marca como opcional.
        extra["organizer"] = org
    cat = cat_label(ev.get("categoria", "otros"))
    sinop = str(ev.get("sinopsis") or "").strip()
    # La sinopsis solo se ve en la página de la obra: en el resto se deja la
    # descripción armada, para no marcar un texto que no está a la vista.
    extra["description"] = (sinop if (sinop and con_elenco) else
                            f"{_sin_gritos(titulo)}: {cat.lower()} en {sala or 'La Plata'}, La Plata.")
    return extra


def render_schema_eventos(eventos_semana: list[dict], con_elenco: bool = False,
                          como_lista: bool = True) -> str:
    """JSON-LD (Schema.org) con los datos completos de cada función, para que
    Google los entienda y los muestre como resultados ricos.

    Va en las páginas de un show (como_lista=False: los eventos sueltos, que es
    lo que Google pide para la página propia de un evento) y en las de una
    sala. Los listados generales usan render_schema_listado().
    """
    items = []
    for i, ev in enumerate(eventos_semana[:40], 1):
        try:
            f = parse_fecha(ev["fecha"])
        except Exception:
            continue
        datos = venue_info(evento_lugar(ev))
        # PostalAddress en vez de un string suelto: es lo que Google espera
        # para poder mostrar el evento con su ubicación.
        lugar_ld = {"@type": tipo_sala_schema(datos["nombre"]), "name": datos["nombre"]}
        vc = venue_canonico(evento_lugar(ev))
        if vc:
            # Mismo @id que en la página de la sala: es la misma entidad.
            lugar_ld["@id"] = f"https://movete.info/en-vivo/sala/{vc['slug']}/#lugar"
        lugar_ld["address"] = postal_address(
            datos["direccion"] or ev.get("direccion"))
        geo = geo_schema(datos["lat"], datos["lng"])
        if geo:
            lugar_ld["geo"] = geo
        ev_ld = {
            "@type": _TIPO_EVENTO.get(ev.get("categoria", ""), "Event"),
            "name": evento_titulo(ev),
            "startDate": fecha_schema(f),
            # Las fuentes no traen la duración. Solo el día: dice que termina
            # esa misma fecha sin inventar una hora (Search Console pedía
            # endDate en los 309 eventos).
            "endDate": f.date().isoformat(),
            "eventStatus": "https://schema.org/EventScheduled",
            "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "location": lugar_ld,
        }
        ev_ld.update(campos_extra_schema(ev, datos["nombre"], con_elenco))
        items.append({"@type": "ListItem", "position": i, "item": ev_ld})
    if not items:
        return ""
    if como_lista:
        data = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items}
    else:
        sueltos = [{"@context": "https://schema.org", **i["item"]} for i in items]
        data = sueltos[0] if len(sueltos) == 1 else sueltos
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def render_schema_listado(eventos: list[dict], nombre: str, page_url: str,
                          maximo: int = 60) -> str:
    """JSON-LD de una página que lista muchos shows (hoy, finde, rubros...).

    Google pide que el marcado de Event esté en la página propia de cada
    evento y no en las agendas. Acá va la lista con el link a cada una, sin
    repetir los datos, más las migas de la página.
    """
    items, vistas = [], set()
    for ev in eventos:
        slug = obra_slug(ev)
        if not slug or slug in vistas:
            continue
        vistas.add(slug)
        items.append({"@type": "ListItem", "position": len(items) + 1,
                      "url": f"https://movete.info/en-vivo/obra/{slug}/",
                      "name": evento_titulo(ev)})
        if len(items) == maximo:
            break
    data = {"@context": "https://schema.org", "@type": "CollectionPage",
            "@id": page_url, "url": page_url, "name": nombre, "inLanguage": "es-AR",
            "isPartOf": {"@id": "https://movete.info/#sitio"},
            "publisher": {"@id": "https://movete.info/#organizacion"}}
    if items:
        data["mainEntity"] = {"@type": "ItemList", "itemListElement": items}
    pasos = MIGAS_BASE if page_url == MIGAS_BASE[-1][1] else MIGAS_BASE + [(nombre, page_url)]
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>" + schema_migas(pasos))


def render_html(
    eventos: list[dict],
    generado: str,
    hoy: date | None = None,
    categoria: str | None = None,
    page_url: str | None = None,
    desde: date | None = None,
) -> tuple[str, dict]:
    """page_url fuerza el canonical y el og:url de la pagina.

    desde: primer dia de la ventana de 7 dias que se muestra. Sin el, es el
    jueves de la edicion (la edicion fechada, foto fija jueves a miercoles).
    Las paginas vigentes (/en-vivo/, rubros) pasan el dia de la corrida: asi
    el domingo muestran de domingo a sabado, igual que el mapa y la portada,
    y no se quedan en el miercoles mientras el mapa ya muestra el finde que
    viene (pasaba el 13/12/2026).

    Sin este parametro, la edicion archivada salia con el canonical de la
    portada: le decia a Google "no me indexes, indexa /en-vivo/" justo en las
    URLs permanentes que son la apuesta SEO del proyecto.
    """
    hoy = hoy or date.today()
    eventos = normalizar_categorias(eventos)
    if categoria == "actividades":
        categoria = "otros"
    jueves = jueves_de_edicion(hoy)
    slug = slug_edicion(jueves)
    inicio = desde or jueves

    eventos = [ev for ev in eventos if ev.get("categoria") != "cine" and ev.get("fecha")]
    cuentas = contar_categorias_semana(eventos, inicio)
    bloque_destacado = (
        render_destacado_under(elegir_destacado_under(eventos, inicio))
        if not categoria else ""
    )
    bloque_antiheroes = (
        render_antiheroes(elegir_antiheroes(eventos, inicio, cuentas))
        if not categoria else ""
    )
    if categoria:
        eventos = [ev for ev in eventos if ev.get("categoria", "otros") == categoria]
    if categoria == "stand-up":
        eventos = agregar_evento_fijo_stand_up(eventos, viernes_de_ventana(inicio))
    semana = [
        ev for ev in eventos
        if ev.get("destacado") or en_esta_semana(ev["fecha"], inicio)
    ]
    semana.sort(key=lambda e: (0 if e.get("destacado") else 1, e.get("fecha", "")))

    rango = etiqueta_rango(inicio)
    categoria_label = cat_label(categoria) if categoria else ""
    seo_titles = {
        "teatro": f"Cartelera de teatro en La Plata · Obras de esta semana · MoVeTe",
        "musica": f"Recitales en La Plata · Música en vivo esta semana · MoVeTe",
        "infantil": f"Obras infantiles en La Plata · Teatro para chicos · MoVeTe",
        "stand-up": f"Stand up en La Plata · Shows de comedia esta semana · MoVeTe",
        "otros": f"Más cosas para hacer en La Plata · Cartelera cultural · MoVeTe",
    }
    seo_descriptions = {
        "teatro": f"Cartelera de teatro en La Plata para la semana {rango}: obras, salas independientes, unipersonales y funciones.",
        "musica": f"Recitales y música en vivo en La Plata para la semana {rango}: bandas, conciertos y shows.",
        "infantil": f"Obras infantiles en La Plata para la semana {rango}: teatro, títeres y shows para ir con chicos.",
        "stand-up": f"Stand up en La Plata para la semana {rango}: shows de comedia, ciclos y funciones.",
        "otros": f"Más cosas para hacer en La Plata durante la semana {rango}: actividades culturales, encuentros y propuestas.",
    }
    seo_h1 = {
        "teatro": "Cartelera de teatro en La Plata",
        "musica": "Recitales y música en vivo en La Plata",
        "infantil": "Obras infantiles en La Plata",
        "stand-up": "Stand up en La Plata",
        "otros": "Más cosas para hacer en La Plata",
    }

    page_title = (
        seo_titles.get(categoria, f"{categoria_label} en La Plata · {rango} · MoVeTe")
        if categoria
        # La portada se queda con "Qué hacer / agenda cultural"; esta página
        # apunta a espectáculos, para que las dos no compitan en Google.
        else "Espectáculos en La Plata esta semana: teatro, música y más" if desde
        # La edición fechada nombra su semana: seis páginas compartían título.
        else f"Espectáculos en La Plata {rango}: teatro, música y más"
    )
    page_description = (
        seo_descriptions.get(categoria, f"Cartelera de {categoria_label.lower()} en La Plata. Edición semanal {rango}.")
        if categoria
        else f"Qué hacer en La Plata esta semana: teatro, música en vivo, stand up, danza, talleres y espectáculos. Edición semanal {rango}."
    )
    h1 = seo_h1.get(categoria, f"{categoria_label} en La Plata") if categoria else (
        "Qué hacer en La Plata esta semana" if desde else f"Qué hacer en La Plata {rango}")
    eyebrow = f"{categoria_label} · Edición {slug}" if categoria else f"En vivo · Edición {slug}"
    if desde:
        # Página vigente: se actualiza varias veces por semana. El día de la
        # edición (el jueves) la hacía parecer vieja.
        act = hoy_argentina()
        eyebrow = f"{categoria_label or 'En vivo'} · Actualizado el {act.day}/{act.month}"
    page_url = page_url or (
        f"https://movete.info/en-vivo/{categoria}/" if categoria
        else "https://movete.info/en-vivo/"
    )
    og_image = "https://movete.info/assets/images/og-image.png"
    page_intro = CAT_INTRO_MAIN if not categoria else CAT_INTRO.get(
        categoria, f"Cartelera de {categoria_label.lower()} en La Plata, semana a semana."
    )
    bloque_schema = render_schema_listado(semana, h1, page_url)

    html_doc = PLANTILLA.format(
        slug=esc(slug),
        rango=esc(rango),
        total=len(semana),
        category_nav=category_nav(categoria, cuentas),
        bloque_semana=render_esta_semana(semana),
        bloque_futuro=render_lo_que_se_viene(eventos, inicio),
        generado=esc(generado),
        anio=jueves.year,
        page_title=esc(page_title),
        page_description=esc(page_description),
        h1=esc(h1),
        eyebrow=esc(eyebrow),
        bloque_destacado=bloque_destacado,
        bloque_antiheroes=bloque_antiheroes,
        bloque_schema=bloque_schema,
        page_url=esc(page_url),
        og_image=og_image,
        page_intro=esc(page_intro),
    )

    return html_doc, {
        "slug": slug,
        "rango": rango,
        "esta_semana": len(semana),
        "categoria": categoria or "todas",
    }


def _pagina_categoria_vacia(categoria: str, jueves: date) -> str:
    """Página noindex para una categoría sin eventos esta semana: evita
    404 en links viejos y no genera contenido flaco que a Google no le gusta."""
    label = cat_label(categoria)
    return f"""<!doctype html>
<html lang="es-AR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, follow">
  <link rel="canonical" href="https://movete.info/en-vivo/{esc(categoria)}/">
  <title>{esc(label)} en La Plata · MoVeTe</title>
  <meta name="description" content="Esta semana no hay {esc(label.lower())} en la cartelera en vivo de La Plata. Mirá el resto en MoVeTe.">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="icon" href="/favicon.ico" sizes="32x32">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#ece3c6" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#1a1611" media="(prefers-color-scheme: dark)">
  <link rel="stylesheet" href="/assets/css/movete.css">
</head>
<body id="top">
  <header class="site-header">
    <a class="brand" href="/">MoVeTe<span>●</span></a>
    <nav class="site-nav" aria-label="Secciones principales">
      <a href="/">Inicio</a>
      <a href="/cine/">Cine</a>
      <a href="/en-vivo/" aria-current="page">En vivo</a>
      <a href="/mapa/">Mapa</a>
    </nav>
  </header>
  <main>
    <section class="hero compact">
      <p class="eyebrow">En vivo</p>
      <h1>{esc(label)} en La Plata</h1>
    </section>
    <p class="empty">Esta semana no hay {esc(label.lower())} en cartelera. Volvé a mirar la semana que viene, o descubrí el resto de la movida.</p>
    <p><a class="button small" href="/en-vivo/">Ver toda la cartelera</a></p>
{INVITACION}  </main>
</body>
</html>
"""


LASTMOD_JSON = "data/sitemap-lastmod.json"


def _huella(idx: Path) -> str:
    """Huella del contenido propio de una página: el texto de <main>, sin el
    bloque "Parecido" (cambia cada semana en los shows pasados aunque el show
    no haya cambiado)."""
    try:
        texto = idx.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r"<main\b.*?</main>", texto, re.S)
    cuerpo = m.group(0) if m else texto
    cuerpo = re.sub(r'<h2[^>]*>Parecido, en las próximas semanas</h2>\s*<ul class="obra-parecidos".*?</ul>',
                    "", cuerpo, flags=re.S)
    # "Datos revisados el …" cambia en cada pasada aunque la ficha no cambie.
    cuerpo = re.sub(r'<p class="obra-actualizado".*?</p>', "", cuerpo, flags=re.S)
    cuerpo = re.sub(r"<[^>]+>", " ", cuerpo)
    return hashlib.sha1(" ".join(cuerpo.split()).encode("utf-8")).hexdigest()[:16]


def fechas_de_cambio(root: Path, urls: list[tuple[str, str]], hoy: date) -> dict[str, str]:
    """lastmod real de cada URL del sitemap: el día en que cambió su contenido.

    Se guarda la huella de cada página en data/sitemap-lastmod.json; la fecha
    solo se mueve cuando la huella cambia. Así Google ve qué se tocó en cada
    pasada (martes, jueves, domingo) en vez de un sitemap sin fechas.
    La primera vez una edición fechada arranca con su propia fecha y el resto
    con la del día.
    """
    ruta = root / LASTMOD_JSON
    try:
        previo = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previo = {}
    nuevo: dict[str, dict] = {}
    for loc, inicial in urls:
        idx = root / loc.strip("/") / "index.html"
        huella = _huella(idx)
        if not huella:
            continue
        ant = previo.get(loc) or {}
        if ant.get("huella") == huella and ant.get("fecha"):
            fecha = ant["fecha"]
        elif not ant and inicial:
            fecha = inicial
        else:
            fecha = hoy.isoformat()
        nuevo[loc] = {"fecha": fecha, "huella": huella}
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(nuevo, ensure_ascii=False, indent=0, sort_keys=True) + "\n",
                        encoding="utf-8")
    except OSError as e:
        print(f"[sitemap] no se pudo guardar {LASTMOD_JSON}: {e}")
    return {loc: d["fecha"] for loc, d in nuevo.items()}


DIAS_EDICION_INDEXADA = 28


def retirar_ediciones_viejas(root: Path, jueves: date, dias: int = DIAS_EDICION_INDEXADA) -> int:
    """Ediciones fechadas de más de 4 semanas (/en-vivo/AAAA-MM-DD/ y
    /cine/AAAA-MM-DD/): noindex, follow y canonical propio.

    Nunca tuvieron impresiones en Search Console y entre ellas comparten
    título; varias de julio y agosto de 2026 además apuntaban su canonical a
    la portada de la sección. Con noindex dejan de contar como duplicado y
    Google sigue pasando por sus enlaces. Los archivos no se borran.
    """
    tocadas = 0
    for seccion in ("cine", "en-vivo"):
        d = root / seccion
        if not d.is_dir():
            continue
        for sub in sorted(d.iterdir()):
            idx = sub / "index.html"
            if not (sub.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", sub.name) and idx.exists()):
                continue
            if (jueves - date.fromisoformat(sub.name)).days <= dias:
                continue
            texto = idx.read_text(encoding="utf-8")
            if "noindex" in texto[:900]:
                continue
            propio = f'<link rel="canonical" href="https://movete.info/{seccion}/{sub.name}/">'
            nuevo, n = re.subn(r'<link rel="canonical" href="[^"]*">', propio, texto, count=1)
            m = re.search(r'<meta charset="?utf-8"?\s*/?>', nuevo, re.I)
            if not m:
                continue
            extra = '\n  <meta name="robots" content="noindex, follow">'
            if not n:
                extra += "\n  " + propio
            nuevo = nuevo[:m.end()] + extra + nuevo[m.end():]
            idx.write_text(nuevo, encoding="utf-8")
            tocadas += 1
    return tocadas


_MARCA_ALIAS_INI = "# --- Alias de obra (generado por movete-espectaculos, no editar a mano) ---"
_MARCA_ALIAS_FIN = "# --- fin alias de obra ---"


def escribir_redirects_alias(root: Path, alias: dict[str, str]) -> int:
    """301 reales para las variantes de un mismo show.

    La página del alias solo tenía meta refresh + noindex, que no traspasa a
    la principal lo que juntó la URL vieja. Workers aplica _redirects aunque
    exista un archivo en esa ruta, así que la página queda solo de respaldo.
    Las reglas viejas se conservan: una variante que deja de detectarse
    sigue redirigiendo mientras exista su página de alias.
    """
    ruta = root / "_redirects"
    if not ruta.exists():
        return 0
    texto = ruta.read_text(encoding="utf-8")
    pares: dict[str, str] = {}
    m = re.search(re.escape(_MARCA_ALIAS_INI) + r"\n(.*?)" + re.escape(_MARCA_ALIAS_FIN), texto, re.S)
    if m:
        for linea in m.group(1).splitlines():
            partes = linea.split()
            if len(partes) == 3 and partes[2] == "301":
                pares[partes[0]] = partes[1]
        texto = (texto[:m.start()] + texto[m.end():]).rstrip("\n") + "\n"
    for variante, principal in alias.items():
        if variante and principal and variante != principal:
            pares[f"/en-vivo/obra/{variante}/"] = f"/en-vivo/obra/{principal}/"
    # Sin cadenas ni vueltas: si el destino también es alias, se va al final.
    def final(u: str) -> str:
        vistos = {u}
        while pares.get(u) and pares[u] not in vistos:
            u = pares[u]
            vistos.add(u)
        return u
    def pagina(u: str) -> Path:
        return root / u.strip("/") / "index.html"

    def es_alias(u: str) -> bool:
        # Solo se redirige una URL cuya página hoy es de alias: si esa
        # variante volvió a ser un show con página propia, la regla se cae.
        try:
            return 'http-equiv="refresh"' in pagina(u).read_text(encoding="utf-8")[:900]
        except OSError:
            return False

    limpio = {o: final(d) for o, d in pares.items()}
    limpio = {o: d for o, d in limpio.items()
              if o != d and d not in limpio and es_alias(o) and pagina(d).exists() and not es_alias(d)}
    if not limpio:
        ruta.write_text(texto, encoding="utf-8")
        return 0
    bloque = "\n".join([_MARCA_ALIAS_INI] + [f"{o} {d} 301" for o, d in sorted(limpio.items())]
                       + [_MARCA_ALIAS_FIN])
    ruta.write_text(texto.rstrip("\n") + "\n\n" + bloque + "\n", encoding="utf-8")
    return len(limpio)


def generar_sitemap(en_vivo_dir: Path, hoy: date | None = None) -> None:
    """Regenera sitemap.xml: páginas fijas, categorías vigentes (indexables) y
    TODAS las ediciones archivadas de cine y en-vivo (URLs permanentes)."""
    root = Path(en_vivo_dir).parent
    base = "https://movete.info"

    def es_fecha(nombre: str) -> bool:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", nombre))

    def indexable(idx: Path) -> bool:
        return idx.exists() and "noindex" not in idx.read_text(encoding="utf-8")[:900]

    urls: list[tuple[str, str]] = [("/", ""), ("/cine/", ""), ("/cine/pelis/", ""), ("/en-vivo/", "")]

    # Categorías de en-vivo con página indexable (se saltan las noindex/vacías)
    envivo = root / "en-vivo"
    if envivo.is_dir():
        for sub in sorted(envivo.iterdir()):
            if not sub.is_dir() or es_fecha(sub.name) or sub.name in ("actividades", "obra", "sala"):
                continue
            idx = sub / "index.html"
            if idx.exists() and "noindex" not in idx.read_text(encoding="utf-8")[:900]:
                urls.append((f"/en-vivo/{sub.name}/", ""))

    # Ediciones archivadas (URLs permanentes) de cine y en-vivo
    for seccion in ("cine", "en-vivo"):
        d = root / seccion
        if not d.is_dir():
            continue
        for sub in sorted(d.iterdir()):
            # Las ediciones retiradas (noindex, ver retirar_ediciones_viejas)
            # quedan afuera: no se le pide a Google que indexe lo que no va.
            if sub.is_dir() and es_fecha(sub.name) and indexable(sub / "index.html"):
                urls.append((f"/{seccion}/{sub.name}/", sub.name))

    # Páginas fijas por sala de cine (las escribe movete-cine)
    cine_sala_dir = root / "cine" / "sala"
    if cine_sala_dir.is_dir():
        for sub in sorted(cine_sala_dir.iterdir()):
            if sub.is_dir() and (sub / "index.html").exists():
                urls.append((f"/cine/sala/{sub.name}/", ""))

    # Páginas por sala (evergreen, indexables) y su directorio
    sala_dir = root / "en-vivo" / "sala"
    if (sala_dir / "index.html").exists():
        urls.append(("/en-vivo/sala/", ""))
    if sala_dir.is_dir():
        for sub in sorted(sala_dir.iterdir()):
            if sub.is_dir() and (sub / "index.html").exists():
                urls.append((f"/en-vivo/sala/{sub.name}/", ""))

    # Páginas por obra con funciones vigentes (las noindex quedan afuera)
    obra_dir = root / "en-vivo" / "obra"
    if obra_dir.is_dir():
        for sub in sorted(obra_dir.iterdir()):
            idx = sub / "index.html"
            if sub.is_dir() and idx.exists() and "noindex" not in idx.read_text(encoding="utf-8")[:900]:
                urls.append((f"/en-vivo/obra/{sub.name}/", ""))

    vistos: set[str] = set()
    lineas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    fechas = fechas_de_cambio(root, urls, hoy or hoy_argentina())
    for loc, _ in urls:
        if loc in vistos:
            continue
        vistos.add(loc)
        lastmod = fechas.get(loc, "")
        if lastmod:
            lineas.append(f"  <url><loc>{base}{loc}</loc><lastmod>{lastmod}</lastmod></url>")
        else:
            lineas.append(f"  <url><loc>{base}{loc}</loc></url>")
    lineas.append("</urlset>")
    try:
        (root / "sitemap.xml").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"[sitemap] no se pudo escribir: {e}")


def escribir_archivo(en_vivo_dir: Path, jueves: date) -> None:
    """/en-vivo/archivo/: enlaza todas las salas, los shows indexables y las
    ediciones semanales de en vivo y cine. Es el punto de entrada que les
    faltaba a esas páginas: sin ningún enlace interno Google las trata como
    huérfanas (Ahrefs, nov/2026: 118 páginas del sitemap sin enlaces)."""
    out = Path(en_vivo_dir)
    root = out.parent

    def h1_e_indexable(idx: Path) -> tuple[str, bool]:
        texto = idx.read_text(encoding="utf-8")
        m = re.search(r"<h1>(.*?)</h1>", texto, re.S)
        return (html.unescape(m.group(1).strip()) if m else idx.parent.name,
                "noindex" not in texto[:900])

    def lista(items: list[tuple[str, str]]) -> str:
        if not items:
            return '<p class="empty">Todavía no hay.</p>'
        lis = "".join(f'<li><a href="{esc(u)}">{esc(t)}</a></li>' for u, t in items)
        return f'<ul class="archivo-lista" style="line-height:1.7;columns:16rem">{lis}</ul>'

    def paginas(sub: str) -> list[tuple[str, str]]:
        d = out / sub
        res = []
        if d.is_dir():
            for c in d.iterdir():
                idx = c / "index.html"
                if c.is_dir() and idx.exists():
                    t, ok = h1_e_indexable(idx)
                    if ok:
                        res.append((f"/en-vivo/{sub}/{c.name}/", t))
        return sorted(res, key=lambda x: x[1].casefold())

    def ediciones(seccion: str) -> list[tuple[str, str]]:
        d = root / seccion
        if not d.is_dir():
            return []
        res = []
        for c in sorted(d.iterdir(), reverse=True):
            if c.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", c.name) and (c / "index.html").exists():
                f = date.fromisoformat(c.name)
                res.append((f"/{seccion}/{c.name}/", f"Semana del {f.day}/{f.month}/{f.year}"))
        return res

    salas, shows = paginas("sala"), paginas("obra")
    cuerpo = (lista(salas)
              + f'<h2 style="margin-top:28px">Shows ({len(shows)})</h2>' + lista(shows)
              + '<h2 style="margin-top:28px">Ediciones de En vivo</h2>' + lista(ediciones("en-vivo"))
              + '<h2 style="margin-top:28px">Ediciones de Cine</h2>' + lista(ediciones("cine")))
    pagina = PLANTILLA_VENUE.format(
        page_title="Archivo: salas, shows y ediciones · MoVeTe",
        page_description=("Todas las salas, los shows y las ediciones semanales de "
                          "MoVeTe, la cartelera de teatro, música, stand up y cine de La Plata."),
        page_url="https://movete.info/en-vivo/archivo/",
        og_image="https://movete.info/assets/images/og-image.png",
        bloque_schema="",
        eyebrow="Archivo de MoVeTe",
        h1="Salas, shows y ediciones",
        bloque_mapa="",
        titulo_agenda=f"Salas ({len(salas)})",
        bloque_eventos=cuerpo,
        anio=jueves.year,
    ).replace(' aria-current="page"', "", 1)
    destino = out / "archivo" / "index.html"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(pagina, encoding="utf-8")


_DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _fecha_corta(ev: dict) -> str:
    """'vie 26/9' a partir de 'YYYY-MM-DD HH:MM:SS'; '' si no se puede."""
    try:
        d = dia_de_salida(ev.get("fecha") or "")
    except ValueError:
        return ""
    return f"{_DIAS_CORTOS[d.weekday()]} {d.day}/{d.month}"


DESC_MAX = 155


def recortar_desc(texto: str, maximo: int = DESC_MAX) -> str:
    """Meta description de no más de ~155 caracteres: es lo que Google
    muestra en el móvil; lo que sobra se corta igual y se pierde la cola
    (Ahrefs, nov/2026: 496 de 965 páginas pasadas de largo)."""
    texto = " ".join(texto.split())
    if len(texto) <= maximo:
        return texto
    corte = texto[: maximo - 1]
    if " " in corte:
        corte = corte[: corte.rfind(" ")]
    return corte.rstrip(" ,;:·—-(") + "…"


def _sumar_si_entra(desc: str, cola: str, maximo: int = DESC_MAX) -> str:
    return desc + cola if len(desc + cola) <= maximo else desc


def titulo_y_descripcion_venue(nombre: str, direccion: str, eventos_sala: list[dict]) -> tuple[str, str]:
    """Title y meta description de la página de una sala.

    Google ya muestra estas páginas (impresiones altas) pero el CTR era ~1 %
    con un título genérico ("Qué hay en X"). Mostrar lo concreto — cuántas
    funciones, qué obra y qué día — es lo que hace clickear en el resultado.
    """
    titulos = []
    for ev in eventos_sala:
        t = _sin_gritos((ev.get("titulo") or "").strip())
        if t and t not in titulos:
            titulos.append(t)
    n = len(eventos_sala)
    # "Teatro X La Plata", salvo que el nombre ya diga La Plata.
    lugar = nombre if "la plata" in nombre.lower() else f"{nombre} La Plata"

    # "cartelera" es la palabra que la gente agrega al buscar una sala
    # ("teatro argentino la plata cartelera", "pasaje dardo rocha
    # cartelera"): va siempre en el título. Lo que hace clickear es el
    # nombre de lo que viene (dic/2026: las salas tenían miles de
    # impresiones en posición ~10 y CTR de 0,2-0,6 % con "· 4 funciones";
    # se busca "quién toca hoy en el hipódromo", no cuántas funciones hay).
    base = f"{lugar}: cartelera"
    marca = " · MoVeTe"
    if n == 0:
        colas = [" y próximas funciones", ""]
        desc = f"Cartelera de {nombre} en La Plata: próximas funciones, shows y cómo llegar."
    else:
        cuando = _fecha_corta(eventos_sala[0])
        proximo = _titulo_corto(titulos[0])
        y_mas = " y más" if len(titulos) > 1 else ""
        colas = [f" · {proximo} ({cuando}){y_mas}" if cuando else None,
                 f" · {proximo}{y_mas}",
                 f" · {n} funciones" if n > 1 else None,
                 ""]
        colas = [c for c in colas if c is not None]
        prox = f" Próxima: {cuando}." if cuando else ""
        desc = ""
        for k in (3, 2, 1):
            muestra = " · ".join(titulos[:k]) + (" y más" if len(titulos) > k else "")
            desc = f"Cartelera de {nombre}: {muestra}.{prox} Horarios, entradas y cómo llegar."
            if len(desc) <= DESC_MAX:
                break
        else:
            desc = f"Cartelera de {nombre}: {titulos[0]}.{prox} Horarios, entradas y cómo llegar."

    # Google corta el título en ~60 caracteres: de más completo a menos,
    # cada cola con marca y sin marca antes de pasar a una cola más pobre (lo
    # concreto vale más que la marca); si nada entra, se recorta con elipsis.
    candidatos = [base + c + m for c in colas for m in (marca, "")]
    title = next((t for t in candidatos if len(t) <= 62),
                 base[:61].rstrip(" ,·:(") + "…")
    if direccion:
        desc = _sumar_si_entra(desc, f" Dirección: {direccion}.")
    return title, recortar_desc(desc)


def schema_migas(pasos: list[tuple[str, str]]) -> str:
    """BreadcrumbList: Google muestra "MoVeTe › En vivo › Sala X" en el
    resultado en lugar de la URL cruda. pasos = [(nombre, url), ...]."""
    items = [{"@type": "ListItem", "position": i, "name": n, "item": u}
             for i, (n, u) in enumerate(pasos, 1)]
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


MIGAS_BASE = [("MoVeTe", "https://movete.info/"), ("En vivo", "https://movete.info/en-vivo/")]


def render_otros_shows_sala(anteriores: list[dict] | None) -> str:
    """Shows de la sala que hoy no tienen funciones (pasados o que la fuente
    dejó de traer). Sin este enlace sus páginas quedan huérfanas: están en el
    sitemap pero ninguna página las enlaza y Google las valora poco."""
    if not anteriores:
        return ""
    items = "".join(
        f'<li><a href="/en-vivo/obra/{esc(a["slug"])}/">{esc(a["titulo"])}</a>'
        + (f' · {esc(_fecha_larga(a["fecha"]))}' if a.get("fecha") else "") + "</li>"
        for a in anteriores)
    return ('<h2 style="margin-top:28px">Otros shows en esta sala</h2>'
            f'<ul class="sala-anteriores" style="line-height:1.7">{items}</ul>')


def dias_habituales(fechas: list[str]) -> str:
    """'viernes y sábados' si la mayoría clara de las fechas cae ahí; si no, ''.

    Pide al menos 8 fechas y que uno o dos días junten el 60 %: con menos no
    es una costumbre de la sala, es casualidad."""
    fechas = sorted(set(fechas))
    if len(fechas) < 8:
        return ""
    cuenta = Counter(date.fromisoformat(f).weekday() for f in fechas)
    plural = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos"]
    for k in (1, 2):
        tope = cuenta.most_common(k)
        if sum(c for _, c in tope) >= 0.6 * len(fechas):
            return " y ".join(plural[d] for d in sorted(d for d, _ in tope))
    return ""


def render_salas_cerca(venue: dict, salas: list[dict] | None, maximo: int = 5) -> str:
    """Otras salas a menos de 10 cuadras (1 km en línea recta), de la más cercana a la más lejana."""
    if not salas or venue.get("lat") is None:
        return ""
    yo = (venue["lat"], venue["lng"])
    cerca = sorted((round(_distancia_m(yo, (s["lat"], s["lng"]))), s["nombre"], s["slug"])
                   for s in salas if s.get("lat") is not None and s["slug"] != venue["slug"]
                   and not venue_cerrada(s["slug"]))
    items = []
    for m, nombre, slug in cerca:
        if m > 1000 or len(items) == maximo:
            break
        n = round(m / 100)
        dist = "a menos de una cuadra" if n < 1 else f"a {n} cuadra{'s' if n > 1 else ''}"
        items.append(f'<li><a href="/en-vivo/sala/{esc(slug)}/">{esc(nombre)}</a> · {dist}</li>')
    if not items:
        return ""
    return (f'<h2 style="margin-top:28px">Otras salas cerca de {esc(venue["nombre"])}</h2>'
            f'<ul class="salas-cerca" style="line-height:1.8">{"".join(items)}</ul>'
            '<p class="nl-nota">Distancias aproximadas, en línea recta. '
            '<a href="/mapa/">Ver el mapa →</a></p>')


def texto_sala(nombre: str, direccion: str, eventos_sala: list[dict],
               anteriores: list[dict] | None) -> tuple[str, str]:
    """Párrafo fijo de la sala, armado solo con lo que ya registramos.

    Las páginas de sala reciben búsquedas que se repiten todas las semanas
    ("guajira bar", "teatro favaloro"), pero solo tenían la lista de
    funciones: si la semana venía vacía, quedaban casi sin texto. Este
    párrafo dice dónde queda y qué se programa ahí, sin inventar nada.
    Devuelve (html del párrafo, rubro más frecuente)."""
    cats = [e.get("categoria") or "" for e in eventos_sala]
    cats += [a.get("categoria") or "" for a in (anteriores or [])]
    cats = [c for c in cats if c and c not in ("otros", "cine")]
    fechas = [str(e.get("fecha") or "")[:10] for e in eventos_sala]
    fechas += [str(a.get("fecha") or "")[:10] for a in (anteriores or [])]
    fechas = sorted(f for f in fechas if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f))
    n = len(fechas)
    if n < 2:
        return "", (cats[0] if cats else "")
    orden = [c for c, _ in Counter(cats).most_common(2)]
    texto = f"{nombre} queda en {direccion}." if direccion else f"{nombre} es un espacio de La Plata."
    desde = date.fromisoformat(fechas[0])
    texto += f" En MoVeTe llevamos registrados {n} shows ahí desde {MESES[desde.month]} de {desde.year}"
    if orden:
        rubros = " y ".join(cat_label(c).lower() for c in orden)
        texto += f", sobre todo de {rubros}"
    dias = dias_habituales(fechas)
    if dias:
        texto += f". La mayoría fueron {dias}"
    texto += ". Acá abajo están las próximas funciones y los shows que ya pasaron."
    return f'<p class="lead sala-texto">{esc(texto)}</p>', (orden[0] if orden else "")


def preguntas_sala(nombre: str, direccion: str, eventos_sala: list[dict],
                   rubro: str, web: str, masivo: bool) -> tuple[str, str]:
    """Preguntas frecuentes de la sala, con las palabras que usa la gente al
    buscarla. Search Console (dic/2026): "quién toca hoy en el hipódromo de la
    plata", "hipódromo de la plata recitales", "pasaje dardo rocha
    actividades" quedaban en posición 20-29 porque la página no decía nada de
    eso. Solo con datos que ya tenemos; nada de "hoy", porque la página se
    regenera unas veces por semana. Devuelve (html, schema FAQPage)."""
    musica = masivo or rubro == "musica"
    pares = []
    if musica:
        pregunta = f"¿Quién toca en {nombre} y qué recitales vienen?"
    else:
        pregunta = f"¿Qué hay en {nombre} y qué actividades vienen?"
    if eventos_sala:
        vistos, lista = set(), []
        for ev in eventos_sala:
            t = _sin_gritos((ev.get("titulo") or "").strip())
            if not t or t.lower() in vistos:
                continue
            vistos.add(t.lower())
            cuando = _fecha_corta(ev)
            lista.append(f"{t} ({cuando})" if cuando else t)
            if len(lista) == 4:
                break
        resp = ("Las próximas fechas anunciadas son: " + "; ".join(lista)
                + ". La lista completa, con horarios y entradas, está arriba.")
    else:
        resp = ("Por ahora no hay fechas anunciadas. Esta página se actualiza "
                "todas las semanas con lo que publica la sala.")
    pares.append((pregunta, resp))
    if direccion:
        pares.append((f"¿Dónde queda {nombre} y cómo llegar?",
                      f"{nombre} queda en {direccion}. El botón «Cómo llegar» "
                      "abre el recorrido en Google Maps."))
    resp = ("Cada función tiene su botón de entradas o reserva, que lleva a la "
            "venta oficial.")
    if web:
        resp += f" También podés consultar la web oficial de {nombre}."
    pares.append((f"¿Dónde se compran las entradas para {nombre}?", resp))
    pares.append((f"¿Qué hay para hacer este fin de semana en La Plata?",
                  "En la sección Este finde de MoVeTe están todos los shows, "
                  "recitales y obras de viernes a domingo."))

    items = "".join(f"<dt><strong>{esc(q)}</strong></dt><dd style=\"margin:4px 0 14px\">{esc(a)}</dd>"
                    for q, a in pares)
    items = items.replace(esc("En la sección Este finde de MoVeTe"),
                          'En la sección <a href="/en-vivo/fin-de-semana/">Este finde</a> de MoVeTe')
    html_faq = ('<h2 style="margin-top:28px">Preguntas frecuentes</h2>'
                f'<dl class="sala-faq" style="line-height:1.5;max-width:62ch">{items}</dl>')
    data = {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}}
                           for q, a in pares]}
    schema = '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"
    return html_faq, schema


def render_pagina_venue(venue: dict, eventos_sala: list[dict], jueves: date,
                        anteriores: list[dict] | None = None,
                        salas: list[dict] | None = None) -> str:
    """Pagina evergreen de una sala: /en-vivo/sala/<slug>/."""
    nombre = venue["nombre"]
    slug = venue["slug"]
    direccion = (venue.get("direccion") or "").strip()
    page_url = f"https://movete.info/en-vivo/sala/{slug}/"
    n = len(eventos_sala)

    page_title, page_description = titulo_y_descripcion_venue(nombre, direccion, eventos_sala)
    parrafo_sala, rubro_sala = texto_sala(nombre, direccion, eventos_sala, anteriores)
    sobre = venue_sobre(slug)
    if sobre:
        parrafo_sala += f'<p class="sala-sobre">{esc(sobre)}</p>'
    cerrada = venue_cerrada(slug) if not eventos_sala else None
    if cerrada:
        parrafo_sala = (f'<p class="lead sala-texto"><strong>{esc(cerrada[0])}</strong> Quedaba en {esc(direccion)}. '
                        f'Acá quedan los shows que pasaron por ahí. <a href="{esc(cerrada[1])}" target="_blank" '
                        'rel="noopener">Fuente →</a></p>')
        page_description = recortar_desc(f"{cerrada[0]} Shows que pasaron por ahí y otras salas cerca.")
        page_title = f"{nombre} La Plata: cerró · MoVeTe"
    eyebrow = "Espacio en La Plata" if venue.get("masivo") else "Sala en La Plata"

    bloque_mapa = ""
    if direccion:
        maps_url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(direccion)}"
        bloque_mapa = f"""
      <a class="map-link event-map-link" href="{esc(maps_url)}" target="_blank" rel="noopener"
         aria-label="Cómo llegar a {esc(nombre)} en Google Maps">
        <img class="map-icon" src="/assets/icons/google-maps.svg" alt="">
        <span class="map-copy">
          <span class="map-label">Cómo llegar</span>
          <span class="map-address">{esc(direccion)}</span>
        </span>
      </a>"""

    web = venue_web(slug)
    if web:
        bloque_mapa += (
            f'\n      <p class="venue-social"><a href="{esc(web)}" target="_blank"'
            f' rel="noopener">Web oficial y entradas de {esc(nombre)} →</a></p>'
        )
    ig = venue_instagram(slug)
    if ig:
        handle = ig.lstrip("@")
        bloque_mapa += (
            f'\n      <p class="venue-social"><a href="https://instagram.com/{esc(handle)}"'
            f' target="_blank" rel="noopener">Instagram @{esc(handle)}</a></p>'
        )

    musica = bool(venue.get("masivo")) or rubro_sala == "musica"
    if eventos_sala:
        bloque_eventos = "".join(render_evento(e) for e in eventos_sala)
        titulo_agenda = (f"Próximos recitales y shows ({n})" if musica
                         else f"Próximas funciones ({n})")
    else:
        bloque_eventos = ('<p class="empty">Esta sala ya no tiene funciones.</p>' if cerrada else
                          '<p class="empty">Por ahora no hay funciones cargadas en '
                          'esta sala. Volvé a mirar la semana que viene.</p>')
        titulo_agenda = "Agenda"

    place = {"@context": "https://schema.org", "@type": tipo_sala_schema(nombre),
             "@id": f"{page_url}#lugar", "name": nombre, "url": page_url}
    place["address"] = postal_address(direccion)
    geo = geo_schema(venue.get("lat"), venue.get("lng"))
    if geo:
        place["geo"] = geo
    perfiles = [u for u in (web, f"https://www.instagram.com/{ig.lstrip('@')}/" if ig else "") if u]
    if perfiles:
        place["sameAs"] = perfiles
    schema = '<script type="application/ld+json">' + json.dumps(place, ensure_ascii=False).replace("</", "<\\/") + "</script>"
    if eventos_sala:
        schema += render_schema_eventos(eventos_sala)
    schema += schema_migas(MIGAS_BASE + [(nombre, page_url)])
    faq_html, faq_schema = preguntas_sala(nombre, direccion, eventos_sala, rubro_sala,
                                          web, bool(venue.get("masivo")))
    if cerrada:
        faq_html = faq_schema = ""
    schema += faq_schema

    return PLANTILLA_VENUE.format(
        page_title=esc(page_title),
        page_description=esc(page_description),
        page_url=esc(page_url),
        og_image="https://movete.info/assets/images/og-image.png",
        bloque_schema=schema,
        eyebrow=esc(eyebrow),
        h1=esc(nombre),
        bloque_mapa=parrafo_sala + bloque_mapa,
        titulo_agenda=esc(titulo_agenda),
        bloque_eventos=(bloque_eventos + render_otros_shows_sala(anteriores)
                        + render_salas_cerca(venue, salas)
                        + faq_html + bloque_widget_sala(venue.get("slug", ""), eventos_sala)
                        + bloque_mas_para_hacer(rubro_sala)),
        anio=jueves.year,
    )


def _sin_gritos(titulo: str) -> str:
    """'GABRIEL ROLÓN "PALABRA PLENA"' -> 'Gabriel Rolón "Palabra Plena"'.
    Las fuentes a veces cargan todo en mayúsculas; en el resultado de Google
    se lee como spam."""
    letras = [c for c in titulo if c.isalpha()]
    if len(letras) > 6 and sum(c.isupper() for c in letras) / len(letras) > 0.8:
        return titulo.title()
    return titulo


def _titulo_corto(titulo: str) -> str:
    """'ABEL PINTOS presenta Buenaventura Tour' -> 'Abel Pintos'. Para el
    title de la sala alcanza con el nombre del artista o de la obra."""
    corto = re.split(r"\s+(?:presenta|presentan|en concierto)\s+|\s+[-–|]\s+|:\s+",
                     titulo, maxsplit=1, flags=re.I)[0].strip(" \"'")
    return _sin_gritos(corto or titulo)


def _sala_corta(nombre: str) -> str:
    """'Hipódromo de La Plata' -> 'Hipódromo'. En el título ya dice
    'en La Plata'; repetirlo gasta caracteres que Google corta."""
    corto = re.sub(r"\s*(?:-|,|de|en)?\s*La Plata$", "", nombre or "", flags=re.I).strip()
    return corto or (nombre or "")


def _hora(ev: dict) -> str:
    """'21:30' a partir de 'YYYY-MM-DD HH:MM:SS'; '' si no hay hora."""
    h = (ev.get("fecha") or "")[11:16]
    if not re.fullmatch(r"\d\d:\d\d", h) or h == "00:00":
        return ""
    return f"{int(h[:2])}" if h.endswith(":00") else h


def titulo_y_descripcion_obra(titulo: str, eventos_obra: list[dict]) -> tuple[str, str]:
    """Title y description de la página de una obra.

    Search Console (oct/2026): estas páginas juntan miles de impresiones con
    CTR de 0,2-0,4 % ("un poco de ruido la plata": 1.688 impr., 3 clics).
    Quien busca un show quiere saber cuándo y dónde antes de clickear: va en
    el título el día y la sala, y en la descripción la hora, la dirección y
    que hay link a las entradas. Google corta el título en ~60 caracteres."""
    titulo = _sin_gritos(titulo)
    salas, direcciones = [], []
    for ev in eventos_obra:
        info = venue_info(evento_lugar(ev))
        if info["nombre"] and info["nombre"] not in salas:
            salas.append(info["nombre"])
            direcciones.append(info.get("direccion") or "")
    n = len(eventos_obra)
    una_sala = len(salas) == 1
    donde = salas[0] if una_sala else ("varias salas" if salas else "")
    sala_t = _sala_corta(salas[0]) if una_sala else ""
    base = f"{titulo} en La Plata"
    marca = " · MoVeTe"

    if n == 1:
        cuando = _fecha_corta(eventos_obra[0])
        hora = _hora(eventos_obra[0])
        colas = [f" ({cuando}, {sala_t})" if cuando and sala_t else "",
                 f" ({cuando})" if cuando else ""]
        desc = f"{titulo} en La Plata: {cuando}" + (f" a las {hora} h" if hora else "")
        if es_trasnoche(eventos_obra[0].get("fecha")):
            desc = (f"{titulo} en La Plata: noche del {cuando}, "
                    f"desde {hora_trasnoche(eventos_obra[0]['fecha'])}")
        desc += f" en {donde}" if donde else ""
    else:
        desde, hasta = _fecha_corta(eventos_obra[0]), _fecha_corta(eventos_obra[-1])
        rango = f"{desde} al {hasta}" if desde and hasta and desde != hasta else desde
        colas = [f" ({rango}, {sala_t})" if rango and sala_t else "",
                 f": {n} funciones ({rango})" if rango else "",
                 f" ({n} funciones desde {desde})" if desde else "",
                 f": {n} funciones"]
        desc = f"{titulo} en La Plata: {n} funciones" + (f" del {rango}" if " al " in rango else "")
        desc += f" en {donde}" if donde else ""
    desc = desc.rstrip(":")
    if una_sala and direcciones[0]:
        desc = _sumar_si_entra(desc, f" ({direcciones[0]})", DESC_MAX - 30)
    desc += "."
    hay_link = any(str(e.get("url") or "").strip() for e in eventos_obra)
    for cola in ((" Link a las entradas, horarios y cómo llegar." if hay_link
                  else " Horarios, entradas y cómo llegar."), " Entradas y cómo llegar."):
        if len(desc + cola) <= DESC_MAX:
            desc += cola
            break
    desc = recortar_desc(desc)

    candidatos = []
    for c in [c for c in colas if c] + [""]:
        candidatos += [base + c + marca, base + c]
    title = next((t for t in candidatos if len(t) <= 62), base[:61].rstrip(" ,·:(") + "…")
    return title, desc


# ---------------------------------------------------------------- obras pasadas
# Cuando un show termina, su página no se borra ni se saca de Google: queda
# un año con "la última vez en La Plata" y lo que hay parecido esta semana.
# Los artistas que vuelven (Conociendo Rusia, La Vela Puerca) ya tienen la
# URL posicionada cuando anuncian fecha. Pasado el año, noindex.
# El dato de la última función viaja en un <meta name="movete-ultima"> dentro
# de la propia página, así sobrevive entre corridas sin archivo aparte.

DIAS_OBRA_PASADA_INDEXADA = 365
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def datos_ultima_funcion(titulo: str, eventos_obra: list[dict]) -> dict:
    """Lo mínimo para armar la página cuando el show ya pasó."""
    ev = max(eventos_obra, key=lambda e: e.get("fecha", ""))
    vc = venue_canonico(evento_lugar(ev)) or {}
    imagen = next((str(e.get("imagen") or "").strip() for e in eventos_obra
                   if str(e.get("imagen") or "").strip()), "")
    return {"titulo": titulo, "fecha": dia_de_salida(ev["fecha"]).isoformat() if ev.get("fecha") else "",
            "sala": vc.get("nombre") or venue_info(evento_lugar(ev))["nombre"],
            "sala_slug": vc.get("slug", ""), "categoria": ev.get("categoria", "otros"),
            "imagen": imagen}


def meta_ultima(datos: dict) -> str:
    return f'<meta name="movete-ultima" content="{esc(json.dumps(datos, ensure_ascii=False))}">'


def leer_ultima(html_viejo: str) -> dict:
    """Recupera la última función de una página ya generada: primero del
    <meta movete-ultima>; si no está (páginas de antes de este cambio, que
    todavía tenían funciones), del JSON-LD de Event."""
    m = re.search(r'<meta name="movete-ultima" content="([^"]*)">', html_viejo)
    if m:
        try:
            return json.loads(html.unescape(m.group(1)))
        except ValueError:
            pass
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html_viejo, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return {}
    if isinstance(data, dict):
        evs = [it.get("item") for it in data.get("itemListElement", [])] or [data]
    else:
        evs = data
    evs = [e for e in evs if _es_evento_ld(e) and e.get("startDate")]
    if not evs:
        return {}
    ult = max(evs, key=lambda e: e["startDate"])
    sala = (ult.get("location") or {}).get("name", "")
    vc = venue_canonico(sala) or {}
    cat = ""
    mc = re.search(r'<p class="eyebrow">(.*?) en La Plata</p>', html_viejo)
    if mc:
        etiqueta = html.unescape(mc.group(1)).strip().casefold()
        cat = next((k for k, v in CAT_LABEL.items() if v.casefold() == etiqueta), "")
    return {"titulo": html.unescape(ult.get("name", "")), "fecha": ult["startDate"][:10],
            "sala": sala, "sala_slug": vc.get("slug", ""), "categoria": cat or "otros",
            "imagen": next((e.get("image", "") for e in evs if e.get("image")), "")}


def _fecha_larga(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return ""
    return f"{_DIAS_SEMANA[d.weekday()]} {d.day} de {_MESES[d.month - 1]} de {d.year}"


def render_parecidos(parecidos: list[dict]) -> str:
    if not parecidos:
        return ""
    items = "".join(
        f'<li><a href="/en-vivo/obra/{esc(p["slug"])}/">{esc(p["titulo"])}</a>'
        f' · {esc(p["cuando"])}{(" · " + esc(p["sala"])) if p.get("sala") else ""}</li>'
        for p in parecidos)
    return ('<h2 style="margin-top:28px">Parecido, en las próximas semanas</h2>'
            f'<ul class="obra-parecidos" style="line-height:1.7">{items}</ul>')


# Las fichas de cada show son las páginas que más tráfico traen de Google
# (Search Console, nov 2026), pero solo enlazaban arriba con "Inicio" y
# "En vivo". Este bloque les pasa esa autoridad a las páginas de rubro, de
# hoy, del finde y a la portada, con textos que dicen qué hay en cada una.
_CAT_ENLACE = {
    "teatro": "Más teatro en La Plata",
    "musica": "Más música en vivo en La Plata",
    "stand-up": "Más stand up en La Plata",
    "danza": "Más danza en La Plata",
    "infantil": "Más espectáculos infantiles en La Plata",
    "taller": "Más talleres en La Plata",
    "impro": "Más impro en La Plata",
    "humor": "Más humor en La Plata",
    "a-plasticas": "Más muestras y artes plásticas en La Plata",
    "ferias": "Más ferias y fiestas en La Plata",
    "charlas": "Más charlas y letras en La Plata",
}


# Recomendaciones en la ficha de un show activo. Quien llega de Google a una
# obra puntual se iba sin ver nada más: acá se le muestran otros shows del
# mismo día, de la misma sala, de salas a pocas cuadras y del mismo rubro.
# Sin elegir a mano: todo sale de los datos, con el mismo orden para todos.

def _distancia_m(a: tuple, b: tuple) -> float:
    from math import asin, cos, radians, sin, sqrt
    lat1, lng1, lat2, lng2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def indice_recomendaciones(eventos_por_obra: dict[str, list[dict]],
                           titulos: dict[str, str] | None = None) -> dict[str, dict]:
    """Resumen de cada obra activa para cruzarlas entre sí."""
    titulos = titulos or {}
    idx = {}
    for oslug, evs in eventos_por_obra.items():
        evs = sorted(evs, key=lambda e: e.get("fecha", ""))
        primera = evs[0]
        vi = venue_info(evento_lugar(primera))
        vc = venue_canonico(evento_lugar(primera)) or {}
        idx[oslug] = {
            "slug": oslug,
            "titulo": _sin_gritos(titulos.get(oslug) or evento_titulo(primera)),
            "categoria": primera.get("categoria", "otros"),
            "sala": vi["nombre"],
            "sala_slug": vc.get("slug", ""),
            "geo": (vi["lat"], vi["lng"]) if vi.get("lat") is not None else None,
            "dias": sorted({dia_de_salida(e["fecha"]).isoformat() for e in evs if e.get("fecha")}),
            "orden": primera.get("fecha", ""),
            "cuando": _fecha_corta(primera),
        }
    return idx


def elegir_recomendaciones(oslug: str, idx: dict[str, dict], maximo: int = 4) -> list[tuple[str, list[dict]]]:
    """Bloques (título, shows) para la ficha de `oslug`; ningún show se repite."""
    yo = idx.get(oslug)
    if not yo:
        return []
    otros = sorted((o for s, o in idx.items() if s != oslug), key=lambda o: (o["orden"], o["slug"]))
    usados: set[str] = set()
    bloques = []

    def tomar(titulo: str, candidatos, cuando=None):
        lista = []
        for o in candidatos:
            if o["slug"] in usados:
                continue
            lista.append(dict(o, cuando=cuando(o) if cuando else o["cuando"]))
            usados.add(o["slug"])
            if len(lista) == maximo:
                break
        if lista:
            bloques.append((titulo, lista))

    dia = yo["dias"][0] if yo["dias"] else ""
    if dia:
        try:
            d = date.fromisoformat(dia)
            titulo_dia = f"También el {_DIAS_SEMANA[d.weekday()]} {d.day}/{d.month}"
        except ValueError:
            titulo_dia = "También ese día"
        tomar(titulo_dia, (o for o in otros if dia in o["dias"]),
              cuando=lambda o: o["sala"] if o["sala"] not in ("", "La Plata") else o["cuando"])
    if yo["sala_slug"]:
        tomar(f"Más en {yo['sala']}", (o for o in otros if o["sala_slug"] == yo["sala_slug"]))
    if yo["geo"]:
        cerca = sorted(((round(_distancia_m(yo["geo"], o["geo"])), o) for o in otros
                        if o["geo"] and o["sala_slug"] != yo["sala_slug"]),
                       key=lambda t: (t[0], t[1]["orden"]))
        cerca = [dict(o, _m=m) for m, o in cerca if m <= 1000]
        tomar("Cerca, a menos de 10 cuadras", cerca,
              cuando=lambda o: f"{o['cuando']} · {o['sala']} · a {max(1, round(o['_m'] / 100))} cuadras")
    if yo["categoria"] in _CAT_ENLACE:
        tomar(_CAT_ENLACE[yo["categoria"]],
              (o for o in otros if o["categoria"] == yo["categoria"]))
    return bloques


def render_recomendaciones(bloques: list[tuple[str, list[dict]]]) -> str:
    out = []
    for titulo, lista in bloques:
        items = "".join(
            f'<li><a href="/en-vivo/obra/{esc(o["slug"])}/" data-reco="1">{esc(o["titulo"])}</a>'
            f' · {esc(o["cuando"])}</li>' for o in lista)
        out.append(f'<h2 style="margin-top:28px">{esc(titulo)}</h2>'
                   f'<ul class="obra-reco" style="line-height:1.7">{items}</ul>')
    return "".join(out)


def boton_whatsapp(titulo: str, ev: dict, page_url: str) -> str:
    """Botón grande para mandar el show por WhatsApp. Las visitas directas
    (sin referer) ya son ~20 % del total y casi todas vienen de links
    compartidos: cada envío trae gente nueva sin depender de nadie."""
    try:
        f = dia_de_salida(ev["fecha"])
        cuando = f"el {_DIAS_SEMANA[f.weekday()]} {f.day}/{f.month}"
    except Exception:
        cuando = ""
    sala = venue_info(evento_lugar(ev))["nombre"]
    texto = (f"¿Vamos? {titulo}" + (f" {cuando}" if cuando else "")
             + (f" en {sala}" if sala else "") + f": {page_url}?utm_source=whatsapp&utm_medium=compartir")
    href = "https://wa.me/?text=" + quote_plus(texto)
    return (f'\n      <p style="margin-top:14px"><a class="button" href="{esc(href)}" target="_blank" '
            f'rel="noopener" data-share="whatsapp">¿Vamos? Mandalo por WhatsApp</a></p>')


def bloque_widget_sala(slug: str, eventos_sala: list[dict]) -> str:
    """Invita a la sala a mostrar sus funciones en su propia web (/insertar/)."""
    if not slug or not eventos_sala:
        return ""
    return ('<p class="obra-widget" style="margin-top:24px">¿Es tu sala? '
            f'<a href="/insertar/?sala={esc(slug)}">Mostrá estas funciones en tu web '
            'con un código gratis →</a></p>')


def bloque_mas_para_hacer(cat: str) -> str:
    enlaces = []
    if cat in _CAT_ENLACE:
        enlaces.append((f"/en-vivo/{cat}/", _CAT_ENLACE[cat]))
    # La temporada en curso o la que arranca en menos de 50 días (verano,
    # Carnaval...) se enlaza desde todas las fichas: es lo que la hace
    # encontrable y le pasa autoridad justo cuando la gente la busca.
    hoy = hoy_argentina()
    for slug, t in TEMPORADAS.items():
        ini, _ = rango_temporada(slug, hoy)
        if (ini - hoy).days <= 50:
            enlaces.append((f"/en-vivo/{slug}/", t["h1"]))
    enlaces += [
        ("/en-vivo/hoy/", "Qué hacer hoy en La Plata"),
        ("/en-vivo/fin-de-semana/", "Qué hacer este fin de semana"),
        ("/en-vivo/gratis/", "Gratis y a la gorra en La Plata"),
        ("/en-vivo/sala/", "Salas y espacios culturales de La Plata"),
        ("/", "Agenda cultural de La Plata"),
    ]
    items = "".join(f'<li><a href="{u}">{esc(t)} →</a></li>' for u, t in enlaces)
    return ('<h2 style="margin-top:28px">Más para hacer en La Plata</h2>'
            f'<ul class="obra-mas" style="line-height:1.8">{items}</ul>')


_CATS_COMEDIA = {"stand-up", "humor", "impro"}


def bloque_sponsor_comedia(eventos_obra: list[dict]) -> str:
    """Espacio promocional de Tres Empanadas en las páginas de shows de
    comedia. Va identificado como promoción (DECISIONES.md: publicidad y
    editorial separadas) y no sale en los shows del propio club."""
    if not eventos_obra:
        return ""
    if not any(e.get("categoria") in _CATS_COMEDIA for e in eventos_obra):
        return ""
    if any("tres empanadas" in (evento_lugar(e) + " " + evento_titulo(e)).casefold()
           for e in eventos_obra):
        return ""
    utm = "utm_source=movete&amp;utm_medium=obra&amp;utm_campaign=sponsor"
    return f"""
    <section class="ad-box sponsor-card" style="margin-top:28px">
      <div class="sponsor-kicker">
        <img class="sponsor-logo" src="/assets/images/tres-empanadas-comedia.png" alt="Tres Empanadas Comedia" width="36" height="36" decoding="async" loading="lazy">
        <p class="ad-label">Espacio promocional</p>
      </div>
      <h2>¿Más stand up en La Plata?</h2>
      <p>Tres Empanadas Comedia: shows a la gorra todos los jueves y viernes.</p>
      <a class="button small" href="https://tresempanadas.com.ar/reservas/?{utm}">Reservar lugar</a>
      <a class="sponsor-sublink" href="/en-vivo/sala/tres-empanadas-comedia/">Ver las próximas funciones →</a>
    </section>"""


def render_pagina_obra(slug: str, eventos_obra: list[dict], jueves: date,
                       titulo_viejo: str = "", titulo_principal: str = "",
                       alias_de: str = "", ultima: dict | None = None,
                       parecidos: list[dict] | None = None,
                       recomendados: str = "") -> str:
    """Página propia de una obra/show: /en-vivo/obra/<slug>/.

    Con funciones: todas las fechas y salas, JSON-LD Event por función.
    Sin funciones (la obra ya pasó): se deja la página para no generar un
    404, pero con noindex para que Google la saque del índice.
    """
    page_url = f"https://movete.info/en-vivo/obra/{slug}/"
    if alias_de:
        # Variante de otro show: se deja la URL (no se rompe ningún enlace),
        # pero no se indexa y manda a la página principal.
        destino = f"/en-vivo/obra/{alias_de}/"
        titulo = titulo_viejo or slug.replace("-", " ").capitalize()
        page_title = f"{titulo} · MoVeTe"
        page_description = f"{titulo}: las funciones están en la página principal de este show."
        eyebrow = "En La Plata"
        titulo_agenda = "Funciones"
        bloque_eventos = (f'<p class="empty">Las funciones de este show están en '
                          f'<a href="{esc(destino)}">su página principal →</a></p>')
        schema, bloque_intro = "", ""
        robots = (f'<meta name="robots" content="noindex, follow">\n  '
                  f'<meta http-equiv="refresh" content="0; url={esc(destino)}">')
        og_image = "https://movete.info/assets/images/og-image.png"
        # La redireccion de verdad (301) sale de _redirects, ver
        # escribir_redirects_alias(). Esta pagina queda de respaldo.
        page_url = f"https://movete.info{destino}"
    elif eventos_obra:
        titulo = _sin_gritos(titulo_principal or evento_titulo(eventos_obra[0]))
        cat = eventos_obra[0].get("categoria", "otros")
        page_title, page_description = titulo_y_descripcion_obra(titulo, eventos_obra)
        eyebrow = f"{cat_label(cat)} en La Plata"
        n = len(eventos_obra)
        titulo_agenda = "Función" if n == 1 else f"Funciones ({n})"
        # El afiche va una sola vez arriba; en las tarjetas de función se saca.
        bloque_eventos = "".join(
            re.sub(r'\s*<div class="event-card-media">.*?</div>', "",
                   render_evento(e, link_obra=False), flags=re.S).replace(" has-media", "")
            for e in eventos_obra)
        bloque_eventos += bloque_sponsor_comedia(eventos_obra)
        bloque_eventos += recomendados
        bloque_eventos += bloque_mas_para_hacer(cat)
        schema = render_schema_eventos(eventos_obra, con_elenco=True, como_lista=False)
        imagen = next((str(e.get("imagen") or "").strip() for e in eventos_obra
                       if str(e.get("imagen") or "").strip()), "")
        bloque_intro = ""
        if imagen:
            # Alto fijo: el lugar queda reservado antes de que llegue la imagen y no
            # empuja el resto de la página (CLS). Es lo primero que se ve: sin lazy.
            bloque_intro = (f'<img class="obra-afiche" src="{esc(imagen)}" alt="{esc(titulo)}" '
                            'style="display:block;height:min(420px,90vw);width:auto;max-width:100%;'
                            'object-fit:contain;border-radius:18px;margin-top:12px" '
                            'fetchpriority="high" decoding="async" '
                            'onerror="this.style.visibility=\'hidden\'">')
        grande = next((str(e.get("imagen_grande") or "").strip() for e in eventos_obra
                       if str(e.get("imagen_grande") or "").strip()), "")
        og_image = grande or imagen or "https://movete.info/assets/images/og-image.png"
        robots = meta_ultima(datos_ultima_funcion(titulo, eventos_obra))
        sinop = next((str(e.get("sinopsis") or "").strip() for e in eventos_obra
                      if str(e.get("sinopsis") or "").strip()), "")
        if not sinop:
            # Sin texto de la fuente: el resumen con los datos que sí hay.
            resumen = resumen_obra(titulo, eventos_obra)
            if resumen:
                bloque_intro += (f'<p class="obra-resumen" style="max-width:62ch;margin:14px 0 4px;'
                                 f'line-height:1.5">{esc(resumen)}</p>')
        if sinop:
            # Las primeras frases del texto de difusión de la sala (lo recorta
            # el scraper): da a la página algo propio que leer y que Google
            # pueda asociar a la obra.
            bloque_intro += (f'<p class="obra-sinopsis" style="max-width:62ch;margin:14px 0 4px;'
                             f'line-height:1.5">{esc(sinop)}</p>')
        # El botón principal dice qué hace (comprar, reservar, consultar)
        # y lleva al link de la próxima función.
        prox = next((e for e in eventos_obra if evento_url(e)), None)
        if prox:
            bloque_intro += (f'\n      <p style="margin-top:14px"><a class="button" href="{esc(evento_url(prox))}" '
                             f'target="_blank" rel="noopener">{esc(texto_accion(prox))}</a></p>')
        bloque_intro += boton_whatsapp(titulo, eventos_obra[0], page_url)
        bloque_intro += enlace_fiestas(eventos_obra)
        bloque_eventos += link_avisar_error(titulo, page_url)
    elif ultima and ultima.get("fecha") and (
            jueves - date.fromisoformat(ultima["fecha"][:10])).days <= DIAS_OBRA_PASADA_INDEXADA:
        titulo = _sin_gritos(titulo_viejo or ultima.get("titulo") or slug.replace("-", " ").capitalize())
        sala = ultima.get("sala", "")
        cuando = _fecha_larga(ultima["fecha"])
        page_title = next((t for t in (f"{titulo} en La Plata: próximas fechas · MoVeTe",
                                       f"{titulo} en La Plata: próximas fechas",
                                       f"{titulo} en La Plata · MoVeTe") if len(t) <= 62),
                          f"{titulo} en La Plata"[:61] + "…")
        # Si la fecha guardada todavía no llegó (la fuente dejó de traer el
        # show), no se puede decir "fue": se dice que estaba anunciada.
        ya_paso = ultima["fecha"][:10] < jueves.isoformat()
        verbo = "la última función fue el" if ya_paso else "tenía función anunciada el"
        page_description = (f"{titulo} en La Plata: {verbo} {cuando}"
                            + (f" en {sala}" if sala else "") + ".")
        page_description = recortar_desc(_sumar_si_entra(
            page_description, " Las próximas fechas aparecen acá apenas se anuncien."))
        cat = ultima.get("categoria") or "otros"
        eyebrow = f"{cat_label(cat)} en La Plata"
        titulo_agenda = "Próximas fechas"
        link_sala = (f' en <a href="/en-vivo/sala/{esc(ultima["sala_slug"])}/">{esc(sala)}</a>'
                     if ultima.get("sala_slug") and sala else (f" en {esc(sala)}" if sala else ""))
        bloque_eventos = (
            '<p class="empty">Por ahora no hay funciones anunciadas en La Plata. '
            + (f'La última fue el {esc(cuando)}{link_sala}.</p>' if ya_paso else
               f'Tenía función anunciada el {esc(cuando)}{link_sala}: confirmá con la sala.</p>')
            + render_parecidos(parecidos or [])
            + bloque_mas_para_hacer(ultima.get("categoria") or "otros"))
        schema = ""
        imagen = ultima.get("imagen", "")
        bloque_intro = ""
        if imagen:
            bloque_intro = (f'<img class="obra-afiche" src="{esc(imagen)}" alt="{esc(titulo)}" '
                            'style="display:block;height:min(320px,80vw);width:auto;max-width:100%;'
                            'object-fit:contain;border-radius:18px;margin-top:12px;opacity:.85" '
                            'decoding="async" onerror="this.style.display=\'none\'">')
        og_image = imagen or "https://movete.info/assets/images/og-image.png"
        robots = meta_ultima(ultima)
    else:
        titulo = titulo_viejo or slug.replace("-", " ").capitalize()
        page_title = f"{titulo} · MoVeTe"
        page_description = f"{titulo}: por ahora no hay funciones anunciadas en La Plata."
        eyebrow = "En La Plata"
        titulo_agenda = "Funciones"
        bloque_eventos = ('<p class="empty">Por ahora no hay funciones anunciadas. '
                          '<a href="/en-vivo/">Mirá qué hay esta semana →</a></p>')
        schema, bloque_intro, robots = "", "", '<meta name="robots" content="noindex">'
        if ultima:
            robots += "\n  " + meta_ultima(ultima)
        og_image = "https://movete.info/assets/images/og-image.png"

    if not alias_de and "noindex" not in robots:
        sala_vc = None
        if eventos_obra:
            salas = {(venue_canonico(evento_lugar(e)) or {}).get("slug") for e in eventos_obra}
            if len(salas) == 1:
                sala_vc = venue_canonico(evento_lugar(eventos_obra[0]))
        elif ultima and ultima.get("sala_slug") and ultima.get("sala"):
            sala_vc = {"slug": ultima["sala_slug"], "nombre": ultima["sala"]}
        pasos = list(MIGAS_BASE)
        if sala_vc:
            pasos.append((sala_vc["nombre"], f"https://movete.info/en-vivo/sala/{sala_vc['slug']}/"))
        schema += schema_migas(pasos + [(titulo, page_url)])

    html = PLANTILLA_VENUE.format(
        page_title=esc(page_title),
        page_description=esc(page_description),
        page_url=esc(page_url),
        og_image=esc(og_image),
        bloque_schema=schema,
        eyebrow=esc(eyebrow),
        h1=esc(titulo),
        bloque_mapa=bloque_intro,
        titulo_agenda=esc(titulo_agenda),
        bloque_eventos=bloque_eventos,
        anio=jueves.year,
    )
    if robots:
        html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  ' + robots, 1)
    return html.replace("Confirmá horarios y disponibilidad con la sala.",
                        "Confirmá horarios y disponibilidad con la sala o la ticketera.")


# ---------------------------------------------------------------- hoy / finde
# Páginas con URL fija para las búsquedas "qué hacer hoy en La Plata" y "qué
# hacer este fin de semana". Las ediciones fechadas no juntan historia en
# Google (cada semana es una URL nueva); éstas sí. Se regeneran en cada
# corrida (martes, jueves y domingo) y un script en la página oculta los días
# que ya pasaron, así nunca muestran el pasado aunque la corrida sea vieja.

_SCRIPT_DIAS_PASADOS = """
<script>
(function () {
  var hoy = new Date().toLocaleDateString("en-CA", {timeZone: "America/Argentina/Buenos_Aires"});
  // Los bloques del día siguen a la vista hasta las 6: a la 1 de la madrugada
  // las fiestas de esa noche recién empiezan.
  var noche = new Date(Date.now() - 6 * 36e5).toLocaleDateString("en-CA", {timeZone: "America/Argentina/Buenos_Aires"});
  var visibles = 0;
  document.querySelectorAll("[data-hasta]").forEach(function (s) {
    if (s.getAttribute("data-hasta") < noche) { s.style.display = "none"; }
  });
  document.querySelectorAll("[data-dia]").forEach(function (s) {
    if (s.getAttribute("data-dia") < noche) { s.style.display = "none"; } else { visibles++; }
    if (s.getAttribute("data-dia") === hoy) {
      var h = s.querySelector("h2"); if (h) { h.textContent = "Hoy · " + h.textContent; }
    }
  });
  if (!visibles) { var v = document.getElementById("agenda-vacia"); if (v) { v.hidden = false; v.style.display = ""; } }
})();
</script>"""

# /en-vivo/hoy/ trae la semana en el HTML (se regenera tres veces por semana y
# así sirve todos los días), pero a la vista queda solo el primer día con
# funciones; el botón va sumando los siguientes. Sin JavaScript se ve todo.
_SCRIPT_UN_DIA = """
<script>
(function () {
  var dias = Array.prototype.filter.call(document.querySelectorAll(".agenda-compacta .day-block[data-dia]"),
    function (s) { return s.style.display !== "none"; });
  if (dias.length < 2) return;
  dias.slice(1).forEach(function (s) { s.hidden = true; });
  var manana = new Date(Date.now() + 864e5).toLocaleDateString("en-CA", {timeZone: "America/Argentina/Buenos_Aires"});
  var pie = document.createElement("p"), boton = document.createElement("button"), i = 1;
  pie.className = "agenda-siguiente";
  boton.type = "button"; boton.className = "button";
  function rotulo() {
    var s = dias[i], n = s.querySelectorAll(".event-card").length;
    var dia = s.getAttribute("data-dia") === manana ? "mañana" : s.querySelector("h2").textContent.toLowerCase();
    boton.textContent = "Ver " + dia + " (" + n + (n === 1 ? " evento)" : " eventos)");
  }
  boton.addEventListener("click", function () {
    var s = dias[i++];
    s.hidden = false;
    if (i < dias.length) { s.after(pie); rotulo(); } else { pie.remove(); }
    s.scrollIntoView({block: "start"});
    var h = s.querySelector("h2"); h.tabIndex = -1; h.focus({preventScroll: true});
  });
  rotulo(); pie.appendChild(boton); dias[0].after(pie);
})();
</script>"""

_DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def hoy_argentina() -> date:
    """Fecha de hoy en La Plata (el runner de GitHub corre en UTC)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    except Exception:
        return (datetime.utcnow() - timedelta(hours=3)).date()


def dias_finde(hoy: date) -> list[date]:
    """Viernes, sábado y domingo del finde que viene. Si hoy ya es finde,
    el finde en curso (desde hoy)."""
    wd = hoy.weekday()
    if wd >= 4:  # viernes, sábado o domingo
        viernes = hoy - timedelta(days=wd - 4)
    else:
        viernes = hoy + timedelta(days=4 - wd)
    return [viernes + timedelta(days=i) for i in range(3)]


def _bloques_por_dia(eventos: list[dict], dias: list[date]) -> tuple[str, list[dict]]:
    por_dia: dict[date, list[dict]] = defaultdict(list)
    for ev in eventos:
        try:
            d = dia_de_salida(ev["fecha"])
        except Exception:
            continue
        if d in dias:
            por_dia[d].append(ev)
    bloques, usados = [], []
    for d in dias:
        evs = sorted(por_dia.get(d, []), key=lambda e: e.get("fecha", ""))
        if not evs:
            continue
        usados += evs
        filas = "\n".join(render_evento(ev) for ev in evs)
        bloques.append(
            f'\n      <section class="day-block" data-dia="{d.isoformat()}">'
            f'\n        <h2>{esc(etiqueta_dia(d))}</h2>'
            f'\n        <div class="grid cards">{filas}</div>\n      </section>')
    return "\n".join(bloques), usados


# Orden de los rubros al elegir los planes del finde: uno de cada uno por
# vuelta. Sin preferencia editorial por ningún rubro ni sala.
_ORDEN_PLANES = ["teatro", "musica", "infantil", "stand-up", "danza", "ferias",
                 "charlas", "a-plasticas", "humor", "impro", "taller", "otros"]


def elegir_planes(eventos: list[dict], maximo: int = 10) -> list[dict]:
    """Hasta 10 planes del finde con imagen, uno por show, alternando rubros.

    Google Discover (el feed del celular) muestra sobre todo páginas con
    imagen grande y una lista corta de recomendaciones: la página del finde
    abre con esto y sigue con la agenda completa día por día."""
    por_cat: dict[str, list[dict]] = defaultdict(list)
    vistos = set()
    for ev in sorted(eventos, key=lambda e: e.get("fecha", "")):
        if not str(ev.get("imagen") or "").strip():
            continue
        clave = obra_slug(ev) or evento_titulo(ev).lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        cat = ev.get("categoria") or "otros"
        por_cat[cat if cat in _ORDEN_PLANES else "otros"].append(ev)
    elegidos = []
    while len(elegidos) < maximo and any(por_cat.values()):
        for cat in _ORDEN_PLANES:
            if por_cat.get(cat) and len(elegidos) < maximo:
                elegidos.append(por_cat[cat].pop(0))
    return sorted(elegidos, key=lambda e: e.get("fecha", ""))


_ZONA_NORTE = re.compile(r"\b(city bell|gonnet|villa elisa)\b")


def es_zona_norte(ev: dict) -> bool:
    """City Bell, Gonnet o Villa Elisa, según la dirección confirmada de la sala
    o el lugar que trae la fuente."""
    lugar = evento_lugar(ev)
    texto = _normalizar(lugar + " " + venue_info(lugar)["direccion"])
    return bool(_ZONA_NORTE.search(texto))


# Escena independiente, para que los shows grandes le deriven público en el
# "Sigue leyendo" de movete-info (16/12/2026, Tres: "el caro que traccione al
# barato"; NO se muestra ningún rótulo ni página "under", pidió no mencionarlo).
# Criterio: artes escénicas y música en salas que NO son
# estadios, teatros oficiales/institucionales ni espacios públicos, y que no
# venden por las ticketeras de los shows grandes. Precio no se usa porque las
# fuentes casi nunca lo traen. Las mismas reglas para todos, Tres Empanadas
# incluido (DECISIONES.md: nada de ventaja editorial encubierta).
_RUBROS_UNDER = {"teatro", "stand-up", "humor", "impro", "musica", "danza", "infantil"}
_FUENTES_GRANDES = {"livepass", "plateauno", "ticketek", "allaccess"}
_SALAS_NO_UNDER = re.compile(
    r"\b(teatro argentino|centro provincial de las artes|sala (alberto )?ginastera|sala piazzolla"
    r"|coliseo podesta|teatro (de la )?opera|teatro (de la )?unlp|teatro municipal|cine teatro munic"
    r"|hipodromo|estadio|parque civico|plaza moreno|plaza san martin|basilica|catedral"
    r"|pasaje dardo rocha|centro cultural kirchner|republica de los ninos|calle nueva york"
    r"|espacio incaa|cine select|cine ecoselect|espacio live|teatro metro)\b")


def es_under(ev: dict) -> bool:
    """True si el evento es de la escena independiente (ver _SALAS_NO_UNDER)."""
    if ev.get("categoria", "otros") not in _RUBROS_UNDER:
        return False
    if str(ev.get("fuente") or "").lower() in _FUENTES_GRANDES:
        return False
    lugar = evento_lugar(ev)
    norm = _normalizar(lugar)
    if not norm or norm == "la plata" or venue_masivo(lugar):
        return False
    return not _SALAS_NO_UNDER.search(norm + " " + _normalizar(venue_info(lugar)["nombre"]))


def render_pagina_agenda(tipo: str, eventos: list[dict], hoy: date) -> str:
    """tipo 'hoy' (los próximos 7 días, empezando por hoy), 'fin-de-semana',
    'gratis' o 'city-bell' (los próximos 30 días)."""
    eventos = [e for e in normalizar_categorias(eventos)
               if e.get("categoria") != "cine" and e.get("fecha")]
    if tipo == "hoy":
        dias = [hoy + timedelta(days=i) for i in range(7)]
        page_title = "Qué hacer hoy en La Plata · Teatro, recitales y stand up · MoVeTe"
        h1 = "Qué hacer hoy en La Plata"
        eyebrow = "La Plata · Agenda del día"
        intro = ("Teatro, música en vivo, stand up y más para hoy en La Plata. "
                 "Al final podés pasar a mañana y a los días que siguen.")
        titulo_agenda = "Agenda día por día"
        otro = '<a href="/en-vivo/fin-de-semana/">Ver este fin de semana →</a>'
    elif tipo == "gratis":
        # "Espectáculos gratis en La Plata": solo lo que la fuente dice que es
        # gratis o a la gorra (modo_gratis). Precio sin dato NO cuenta.
        dias = [hoy + timedelta(days=i) for i in range(30)]
        eventos = [e for e in eventos if modo_gratis(e)]
        page_title = "Espectáculos gratis y a la gorra en La Plata · MoVeTe"
        h1 = "Gratis y a la gorra en La Plata"
        eyebrow = "La Plata · Salir sin gastar"
        intro = ("Shows, recitales, teatro y actividades gratuitas o a la gorra en La Plata "
                 "durante el próximo mes. Solo aparece lo que la sala anuncia como gratis o a la gorra.")
        titulo_agenda = "Día por día"
        otro = '<a href="/en-vivo/hoy/">Ver todo lo de hoy →</a>'
    elif tipo == "city-bell":
        dias = [hoy + timedelta(days=i) for i in range(30)]
        eventos = [e for e in eventos if es_zona_norte(e)]
        page_title = "Qué hacer en City Bell, Gonnet y Villa Elisa · MoVeTe"
        h1 = "Qué hacer en City Bell, Gonnet y Villa Elisa"
        eyebrow = "La Plata · Zona norte"
        intro = ("Teatro, música en vivo y salidas en City Bell, Gonnet y Villa Elisa "
                 "durante el próximo mes.")
        titulo_agenda = "Día por día"
        otro = '<a href="/mapa/city-bell/">Ver en el mapa →</a>'
    else:
        dias = dias_finde(hoy)
        v, sab, dom = dias
        rango = (f"viernes {v.day}, sábado {sab.day} y domingo {dom.day} de {MESES[dom.month]}"
                 if v.month == dom.month else
                 f"viernes {v.day}/{v.month}, sábado {sab.day}/{sab.month} y domingo {dom.day}/{dom.month}")
        # Con las fechas en el título: quien busca "qué hacer este finde" ve
        # que la página es de este finde y no de uno viejo.
        fechas_t = (f"{v.day} al {dom.day} de {MESES[dom.month]}" if v.month == dom.month
                    else f"{v.day}/{v.month} al {dom.day}/{dom.month}")
        page_title = next((t for t in (
            f"Qué hacer este fin de semana en La Plata ({fechas_t})",
            f"Qué hacer el finde en La Plata ({fechas_t})")
            if len(t) <= 62), "Qué hacer este fin de semana en La Plata · MoVeTe")
        h1 = "Qué hacer este fin de semana en La Plata"
        eyebrow = f"La Plata · Finde del {v.day}/{v.month} al {dom.day}/{dom.month}"
        intro = f"Teatro, recitales, stand up y salidas para el {rango} en La Plata."
        titulo_agenda = "Viernes, sábado y domingo"
        otro = '<a href="/en-vivo/hoy/">Ver qué hay hoy →</a>'

    bloques, usados = _bloques_por_dia(eventos, dias)
    n = len(usados)
    og_image = "https://movete.info/assets/images/og-image.png"
    if tipo != "hoy":
        planes = elegir_planes(usados)
        if len(planes) >= 3:
            filas = "\n".join(render_evento(ev) for ev in planes)
            bloques = (f'\n      <section class="planes-block">'
                       f'\n        <h2>{len(planes)} planes para este finde</h2>'
                       f'\n        <div class="grid cards">{filas}</div>\n      </section>\n' + bloques)
            og_image = next((str(e.get("imagen_grande") or "").strip() for e in planes
                             if str(e.get("imagen_grande") or "").strip()), og_image)
    if tipo == "gratis":
        page_description = (f"{n} espectáculos gratis y a la gorra en La Plata este mes: teatro, "
                            "recitales, stand up y actividades, con día, hora y sala.")
    elif tipo == "city-bell":
        page_description = (f"{n} funciones en City Bell, Gonnet y Villa Elisa este mes: teatro, "
                            "música en vivo y salidas, con día, hora y sala.")
    elif tipo == "hoy":
        page_description = (f"Qué hacer hoy en La Plata: {n} funciones de teatro, música en vivo, "
                            "stand up y más para hoy y los próximos días. Horarios, salas y entradas.")
    else:
        page_description = recortar_desc(
            f"{n} planes para el {rango} en La Plata: teatro, recitales, "
            "stand up y salidas, con horarios y entradas.")
    vacia = ('<p class="empty" id="agenda-vacia"{}>Ya no quedan funciones cargadas para estos días. '
             '<a href="/en-vivo/">Mirá la cartelera de la semana →</a></p>')
    cuerpo = (bloques + "\n      " + vacia.format(' hidden style="display:none"') if bloques else vacia.format(""))
    cuerpo += _SCRIPT_DIAS_PASADOS
    if tipo == "hoy" and bloques:
        cuerpo = f'<div class="agenda-compacta">{cuerpo}</div>' + _SCRIPT_UN_DIA
    accesos = (f'<p class="home-lead">{esc(intro)}</p>\n      <p class="venue-social">{otro} · '
               '<a href="/en-vivo/teatro/">Teatro</a> · <a href="/en-vivo/musica/">Recitales</a> · '
               '<a href="/en-vivo/stand-up/">Stand up</a> · <a href="/en-vivo/gratis/">Gratis</a> · '
               '<a href="/cine/">Cine</a></p>')
    page_url = f"https://movete.info/en-vivo/{tipo}/"
    html_doc = PLANTILLA_VENUE.format(
        page_title=esc(page_title),
        page_description=esc(recortar_desc(page_description)),
        page_url=esc(page_url),
        og_image=esc(og_image),
        bloque_schema=render_schema_listado(usados, h1, page_url),
        eyebrow=esc(eyebrow),
        h1=esc(h1),
        bloque_mapa=accesos,
        titulo_agenda=esc(titulo_agenda),
        bloque_eventos=cuerpo,
        anio=hoy.year,
    )
    if not usados:
        html_doc = html_doc.replace('<meta charset="utf-8">',
                                    '<meta charset="utf-8">\n  <meta name="robots" content="noindex, follow">', 1)
    return html_doc


# ---------------------------------------------------------------- temporadas
# Búsquedas que explotan en fechas puntuales del año ("qué hacer en vacaciones
# de invierno en La Plata", "carnaval La Plata", "año nuevo La Plata"). Cada
# temporada tiene una URL fija que se llena sola con los shows de esos días:
# así junta historia en Google año tras año. Fuera de temporada, o sin shows
# cargados todavía, queda en noindex (no se muestra una página vacía).

def _pascua(anio: int) -> date:
    """Domingo de Pascua (algoritmo de Meeus/Butcher, calendario gregoriano)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(anio, mes, dia)


def _inicio_semana_santa(anio: int) -> date:
    jueves = _pascua(anio) - timedelta(days=3)
    memoria = date(anio, 3, 24)
    return memoria if memoria == jueves - timedelta(days=1) else jueves


TEMPORADAS = {
    "verano": {
        "rango": lambda y: (date(y, 12, 20), date(y + 1, 2, 28)),
        "title": "Qué hacer en el verano en La Plata · Shows y salidas · MoVeTe",
        "h1": "Qué hacer en el verano en La Plata",
        "intro": ("Teatro, recitales, espectáculos infantiles y salidas para las vacaciones "
                  "de verano en La Plata, de fin de diciembre a fin de febrero."),
        "desc": "Qué hacer en el verano en La Plata: {n} funciones de teatro, música, infantiles y más en las vacaciones. Horarios, salas y entradas.",
    },
    "fiestas": {
        "rango": lambda y: (date(y, 12, 15), date(y + 1, 1, 6)),
        "title": "Navidad y Año Nuevo {fin} en La Plata: fiestas y cenas · MoVeTe",
        "h1": "Navidad y Año Nuevo en La Plata",
        "intro": ("Shows, recitales, ferias y salidas para las fiestas de fin de año en La Plata, "
                  "de mediados de diciembre a Reyes."),
        "desc": "Fiestas de Navidad y Año Nuevo en La Plata: cenas, fiestas, ferias y shows. {n} salidas hasta Reyes, con día, hora, lugar y precio.",
    },
    "carnaval": {
        "rango": lambda y: (_pascua(y) - timedelta(days=50), _pascua(y) - timedelta(days=47)),
        "title": "Carnaval {fin} en La Plata: corsos, fechas y qué hacer · MoVeTe",
        "h1": "Carnaval en La Plata",
        "intro": "Cuándo es, dónde se hacen los corsos de los barrios y qué shows hay el fin de semana largo.",
        "desc": "Carnaval {fin} en La Plata: fechas del feriado, corsos y murgas por barrio, y shows y salidas para el fin de semana largo.",
    },
    "semana-santa": {
        # De Jueves Santo a Pascua; arranca antes si el feriado del 24 de marzo
        # cae pegado (2027: miércoles 24, jueves 25 y viernes 26).
        "rango": lambda y: (_inicio_semana_santa(y), _pascua(y)),
        "title": "Semana Santa {fin} en La Plata: feriados y qué hacer · MoVeTe",
        "h1": "Semana Santa en La Plata",
        "intro": "Qué días son feriado, qué shows y salidas hay, y las celebraciones en la Catedral.",
        "desc": "Semana Santa {fin} en La Plata: feriados, shows y salidas de cada día, y el Vía Crucis y las misas en la Catedral.",
    },
    "vacaciones-de-invierno": {
        "rango": lambda y: (date(y, 7, 11), date(y, 8, 2)),
        "title": "Vacaciones de invierno en La Plata · Qué hacer con chicos · MoVeTe",
        "h1": "Vacaciones de invierno en La Plata",
        "intro": ("Obras infantiles, títeres, cine, talleres y shows para las vacaciones de "
                  "invierno en La Plata, en julio."),
        "desc": "Qué hacer en las vacaciones de invierno en La Plata: {n} funciones de teatro infantil, títeres, talleres y más. Horarios y entradas.",
    },
    "aniversario-de-la-plata": {
        "rango": lambda y: (date(y, 11, 14), date(y, 11, 22)),
        "title": "Aniversario de La Plata · Shows y actividades · MoVeTe",
        "h1": "Aniversario de La Plata",
        "intro": ("La Plata se fundó el 19 de noviembre de 1882. Shows, recitales y salidas "
                  "de la semana del cumpleaños de la ciudad."),
        "desc": "Aniversario de La Plata: {n} funciones de teatro, música y más en la semana del 19 de noviembre. Horarios, salas y entradas.",
    },
}


def rango_temporada(slug: str, hoy: date) -> tuple[date, date]:
    """La temporada en curso o la próxima (nunca una que ya terminó)."""
    rango = TEMPORADAS[slug]["rango"]
    for y in (hoy.year - 1, hoy.year, hoy.year + 1):
        ini, fin = rango(y)
        if slug == "carnaval":
            # Los corsos de los barrios siguen después del feriado: la página
            # no salta al año que viene mientras quede alguno.
            fin = max([fin, *_dias_corsos(y)])
        if fin >= hoy:
            return ini, fin
    return rango(hoy.year + 1)


def _dias_corsos(anio: int) -> list[date]:
    return [date.fromisoformat(f) for *_, dias in CORSOS.get(anio, {}).get("festejos", [])
            for f, _ in dias]


def bloque_carnaval(hoy: date) -> tuple[str, str, str]:
    """Fechas, corsos y preguntas de /en-vivo/carnaval/: (html de arriba, html
    de referencia que va después de los shows, schema FAQPage).

    La gente busca "corsos La Plata" semanas antes de que salga el cronograma.
    Mientras no esté cargado en carnaval.py, se dice que no salió y se muestra
    el del último año como referencia, con el año en cada lugar donde aparece."""
    y = rango_temporada("carnaval", hoy)[0].year
    lunes, martes = _pascua(y) - timedelta(days=48), _pascua(y) - timedelta(days=47)
    sabado = lunes - timedelta(days=2)
    dia = lambda d: f"{d.day} de {MESES[d.month]}"
    cuando = (f"Los feriados de Carnaval {y} son el lunes {dia(lunes)} y el martes {dia(martes)}. "
              f"El fin de semana largo va del sábado {dia(sabado)} al martes {dia(martes)}.")
    publicado = y in CORSOS
    ref = y if publicado else max((a for a in CORSOS if a < y), default=None)
    if publicado:
        corsos = f"Abajo está el cronograma de corsos y festejos barriales de {y}, con lugar, día y hora."
    else:
        corsos = f"Todavía no tenemos el cronograma de corsos de {y}. Lo sumamos acá cuando se publique."
        if ref:
            corsos += (f" Como referencia, en {ref} hubo festejos en Meridiano V, el casco urbano, City Bell, "
                       "Villa Elisa, Gorina, Tolosa, Los Hornos, Olmos, Melchor Romero y Abasto, entre otros barrios.")
    pares = [(f"¿Cuándo es Carnaval {y}?", cuando),
             (f"¿Dónde hay corsos en La Plata en Carnaval {y}?", corsos)]
    html_doc = (f'\n      <section class="carnaval-guia"><h2>Cuándo es Carnaval {y}</h2><p>{esc(cuando)}</p>'
                f'<h2>Corsos y murgas en La Plata {y}</h2><p>{esc(corsos)}</p>')
    lista = ""
    if ref:
        por_barrio: dict[str, list[str]] = {}
        for nombre, donde, barrio, dias in CORSOS[ref]["festejos"]:
            dias = [(f, h) for f, h in dias if not publicado or date.fromisoformat(f) >= hoy]
            if not dias:
                continue
            fechas = "; ".join(f"{_fecha_corta({'fecha': f + ' ' + h + ':00'})}, {h} h" for f, h in dias)
            por_barrio.setdefault(barrio or "Otros barrios", []).append(
                f"<li>{esc(nombre)}: {esc(donde)} ({fechas})</li>")
        if por_barrio:
            titulo = (f"Cronograma de corsos {ref}, por barrio" if publicado
                      else f"Así fueron los corsos de {ref} (fechas ya pasadas)")
            lista += f'<h2 style="margin-top:28px">{titulo}</h2>'
            lista += "".join(f'<p style="margin:14px 0 0"><strong>{esc(b)}</strong></p>'
                                f'<ul style="line-height:1.7;margin-top:4px">{"".join(items)}</ul>'
                                for b, items in por_barrio.items())
            fuentes = " · ".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a>'
                                 for n, u in CORSOS[ref]["fuentes"])
            lista += (f"<p>Es una selección de los festejos publicados. Fuentes: {fuentes}. "
                         "Confirmá antes de ir: si llueve se pueden reprogramar.</p>")
    if publicado:
        html_doc, lista = html_doc + lista, ""
    html_doc += '<p>¿Organizás un corso? <a href="/sumar/">Sumalo gratis a la agenda →</a></p></section>'
    data = {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pares]}
    return html_doc, lista, '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def _es_noche_de_fiestas(d: date) -> bool:
    return (d.month, d.day) in {(12, 24), (12, 25), (12, 31), (1, 1)}


def _item_fiesta(ev: dict) -> str:
    """'Cena de Navidad: jue 24/12, 21:00 h, Hotel Land Plaza ($110.000)'."""
    slug = obra_slug(ev)
    titulo = esc(_sin_gritos(evento_titulo(ev)))
    if slug:
        titulo = f'<a href="/en-vivo/obra/{slug}/">{titulo}</a>'
    f = parse_fecha(ev["fecha"])
    cuando = [_fecha_corta(ev), f"{f.strftime('%H:%M')} h"]
    if es_trasnoche(ev["fecha"]):
        cuando = [f"noche del {_fecha_corta(ev)}, desde {hora_trasnoche(ev['fecha'])}"]
    datos = [*cuando,
             esc(venue_info(evento_lugar(ev))["nombre"] or "")]
    precio = texto_precio(ev)
    return (f'<li data-hasta="{dia_de_salida(ev['fecha']).isoformat()}">{titulo}: '
            + ", ".join(d for d in datos if d) + (f" ({esc(precio)})" if precio else "") + "</li>")


def bloque_resumen_fiestas(eventos: list[dict], hoy: date) -> str:
    """Respuesta directa arriba de /en-vivo/fiestas/.

    Los registros de dic/2026 mostraron que ChatGPT consulta esta página más
    que casi cualquier otra y que la gente llega buscando cenas de Nochebuena
    y fiestas de Navidad y Año Nuevo, que quedaban mezcladas con las ferias
    de toda la quincena. Solo datos que ya están en las tarjetas."""
    _, fin = rango_temporada("fiestas", hoy)
    y = fin.year
    evs = []
    for ev in sorted(eventos, key=lambda e: e.get("fecha", "")):
        f = datetime.combine(dia_de_salida(ev["fecha"]), parse_fecha(ev["fecha"]).time())
        if f.date() >= hoy and _es_noche_de_fiestas(f.date()):
            evs.append((f, ev))
    cenas = [ev for f, ev in evs
             if (f.month, f.day) in {(12, 24), (12, 31)} and f.hour >= 19
             and re.search(r"\bcenas?\b", f"{evento_titulo(ev)} {ev.get('sinopsis') or ''}", re.I)]
    navidad = [ev for f, ev in evs if f.month == 12 and f.day in (24, 25) and ev not in cenas]
    anio_nuevo = [ev for f, ev in evs if (f.month, f.day) in {(12, 31), (1, 1)} and ev not in cenas]
    noches = [n for dia, n in ((24, "Nochebuena"), (31, "Fin de Año"))
              if any(parse_fecha(e["fecha"]).day == dia for e in cenas)]
    partes = []
    for h2, lista in (
            (f"Dónde cenar en {' y '.join(noches)} en La Plata", cenas),
            (f"Fiestas y salidas de Navidad en La Plata (24 y 25/12/{y - 1})", navidad),
            (f"Fiestas de Año Nuevo {y} en La Plata (31/12 y 1/1)", anio_nuevo)):
        if not lista:
            continue
        hasta = max(dia_de_salida(e["fecha"]) for e in lista).isoformat()
        partes.append(f'\n      <section class="fiestas-resumen" data-hasta="{hasta}">'
                      f'<h2>{esc(h2)}</h2><ul style="line-height:1.7">'
                      + "".join(_item_fiesta(e) for e in lista) + "</ul></section>")
    return "".join(partes)


def enlace_fiestas(eventos_obra: list[dict]) -> str:
    """En las fichas de esas noches, arriba: quien llega a una cena o fiesta
    puntual puede ver el resto."""
    if not any(_es_noche_de_fiestas(dia_de_salida(e["fecha"]))
               for e in eventos_obra if e.get("fecha")):
        return ""
    return ('\n      <p style="margin-top:14px"><a href="/en-vivo/fiestas/">'
            'Ver todas las cenas y fiestas de Navidad y Año Nuevo en La Plata →</a></p>')


def bloque_semana_santa(hoy: date) -> tuple[str, str, str]:
    """Feriados y celebraciones de /en-vivo/semana-santa/, con el mismo
    criterio y la misma forma que bloque_carnaval."""
    ini, pascua = rango_temporada("semana-santa", hoy)
    y = pascua.year
    dia = lambda d: f"{d.day} de {MESES[d.month]}"
    jueves, viernes = pascua - timedelta(days=3), pascua - timedelta(days=2)
    cuando = (f"En {y}, el Jueves Santo es el {dia(jueves)} (día no laborable), el Viernes Santo es el "
              f"{dia(viernes)} (feriado) y el Domingo de Pascua es el {dia(pascua)}.")
    if ini < jueves:
        cuando += (f" Además, el {_DIAS_SEMANA[ini.weekday()]} {dia(ini)} es feriado por el Día de la Memoria: "
                   "quedan pegados.")
    publicado = y in CELEBRACIONES
    ref = y if publicado else max((a for a in CELEBRACIONES if a < y), default=None)
    if publicado:
        misa = f"Abajo están los horarios de la Catedral para la Semana Santa de {y}."
    else:
        misa = (f"Todavía no tenemos los horarios de {y}. Los sumamos acá cuando se publiquen."
                + (f" En {ref}, el Vía Crucis por la Paz fue el Viernes Santo a las 19 h, desde la Basílica "
                   "San Ponciano (5 y 48) hasta la Catedral." if ref == 2026 else ""))
    pares = [(f"¿Qué días son feriado en Semana Santa {y}?", cuando),
             (f"¿A qué hora son el Vía Crucis y las misas en la Catedral de La Plata en {y}?", misa)]
    html_doc = (f'\n      <section class="semana-santa-guia"><h2>Qué días son feriado en {y}</h2><p>{esc(cuando)}</p>'
                f'<h2>Vía Crucis y misas en la Catedral</h2><p>{esc(misa)}</p>')
    lista = ""
    if ref:
        items = [f"<li><strong>{esc(q)}</strong> ({date.fromisoformat(f).day}/{date.fromisoformat(f).month}): {esc(d)}</li>"
                 for f, q, d in CELEBRACIONES[ref]["items"] if not publicado or date.fromisoformat(f) >= hoy]
        if items:
            titulo = (f"Celebraciones en la Catedral, {ref}" if publicado
                      else f"Así fue en la Catedral en {ref} (fechas ya pasadas)")
            fuentes = " · ".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a>'
                                 for n, u in CELEBRACIONES[ref]["fuentes"])
            lista = (f'<h2 style="margin-top:28px">{titulo}</h2><ul style="line-height:1.7">{"".join(items)}</ul>'
                     f'<p>Es una selección. Fuentes: {fuentes}. '
                     '<a href="/en-vivo/sala/catedral-de-la-plata/">Cómo llegar a la Catedral →</a></p>')
    if publicado:
        html_doc, lista = html_doc + lista, ""
    html_doc += "</section>"
    data = {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pares]}
    return html_doc, lista, '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


# Temporadas con contenido propio: se indexan aunque falten shows.
GUIAS = {"carnaval": (bloque_carnaval, "Fechas, corsos y shows"),
         "semana-santa": (bloque_semana_santa, "Feriados, shows y celebraciones")}


def render_pagina_temporada(slug: str, eventos: list[dict], hoy: date) -> str:
    t = TEMPORADAS[slug]
    ini, fin = rango_temporada(slug, hoy)
    desde = max(ini, hoy)
    dias = [desde + timedelta(days=i) for i in range((fin - desde).days + 1)]
    eventos = [e for e in normalizar_categorias(eventos)
               if e.get("categoria") != "cine" and e.get("fecha")]
    bloques, usados = _bloques_por_dia(eventos, dias)
    n = len(usados)
    titulo_agenda = "Agenda día por día"
    if slug == "fiestas":
        resumen = bloque_resumen_fiestas(usados, hoy)
        if resumen:
            bloques = resumen + bloques
            titulo_agenda = "Cenas, fiestas y agenda día por día"
    guia, referencia, schema_guia = GUIAS[slug][0](hoy) if slug in GUIAS else ("", "", "")
    vacia = ('<p class="empty" id="agenda-vacia"{}>Todavía no hay funciones cargadas para '
             'estas fechas: se suman a medida que las salas las anuncian. '
             '<a href="/en-vivo/">Mirá la cartelera de esta semana →</a></p>')
    cuerpo = (bloques + "\n      " + vacia.format(' hidden style="display:none"') if bloques else vacia.format(""))
    if guia:
        cuerpo = guia + '\n      <h2 style="margin-top:28px">Shows y salidas, día por día</h2>' + cuerpo + referencia
        titulo_agenda = GUIAS[slug][1]
    # Enlaces entre temporadas: así Google encuentra las que todavía están lejos.
    otras = " · ".join(f'<a href="/en-vivo/{s}/">{esc(TEMPORADAS[s]["h1"])}</a>' for s in GUIAS if s != slug)
    cuerpo += f'<p style="margin-top:28px">Para ir planeando: {otras}</p>'
    cuerpo += _SCRIPT_DIAS_PASADOS + bloque_mas_para_hacer("")
    rango_txt = (f"del {ini.day}/{ini.month} al {fin.day}/{fin.month}/{fin.year}")
    accesos = (f'<p class="home-lead">{esc(t["intro"])}</p>\n      <p class="venue-social">'
               '<a href="/en-vivo/fin-de-semana/">Este fin de semana</a> · '
               '<a href="/en-vivo/infantil/">Infantiles</a> · <a href="/en-vivo/teatro/">Teatro</a> · '
               '<a href="/en-vivo/musica/">Recitales</a> · <a href="/cine/">Cine</a></p>')
    planes = elegir_planes(usados)
    og_image = next((str(e.get("imagen_grande") or "").strip() for e in planes
                     if str(e.get("imagen_grande") or "").strip()),
                    "https://movete.info/assets/images/og-image.png")
    html_doc = PLANTILLA_VENUE.format(
        page_title=esc(t["title"].format(fin=fin.year)),
        page_description=esc(recortar_desc(t["desc"].format(n=n, fin=fin.year))),
        page_url=esc(f"https://movete.info/en-vivo/{slug}/"),
        og_image=esc(og_image),
        bloque_schema=render_schema_listado(
            usados, t["h1"], f"https://movete.info/en-vivo/{slug}/") + schema_guia,
        eyebrow=esc(f"La Plata · {rango_txt}"),
        h1=esc(t["h1"]),
        bloque_mapa=accesos,
        titulo_agenda=esc(titulo_agenda),
        bloque_eventos=cuerpo,
        anio=hoy.year,
    )
    # Menos de 3 funciones es una página casi vacía: no se indexa hasta
    # que la temporada tenga shows anunciados. Las de GUIAS tienen contenido
    # propio (fechas, corsos, celebraciones), así que se indexan siempre y juntan historia.
    if n < 3 and not guia:
        html_doc = html_doc.replace('<meta charset="utf-8">',
                                    '<meta charset="utf-8">\n  <meta name="robots" content="noindex, follow">', 1)
    return html_doc


def escribir_paginas_agenda(eventos: list[dict], out: Path, hoy: date | None = None) -> list[str]:
    hoy = hoy or hoy_argentina()
    salidas = []
    for slug in TEMPORADAS:
        destino = out / slug / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(render_pagina_temporada(slug, eventos, hoy), encoding="utf-8")
        salidas.append(str(destino))
    for tipo in ("hoy", "fin-de-semana", "gratis", "city-bell"):
        destino = out / tipo / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(render_pagina_agenda(tipo, eventos, hoy), encoding="utf-8")
        salidas.append(str(destino))
    return salidas


def render_indice_salas(salas: list[dict], jueves: date) -> str:
    """Directorio /en-vivo/sala/: todas las salas con página, en orden
    alfabético (sin preferencia por ninguna), primero las que tienen
    funciones anunciadas. Página fija para "salas de teatro en La Plata"."""
    def fila(v: dict) -> str:
        n = v.get("n", 0)
        cuenta = f' · <strong>{n} {"función" if n == 1 else "funciones"}</strong>' if n else ""
        dire = re.sub(r",?\s*La Plata\s*$", "", v.get("direccion") or "").strip(" ,")
        return (f'<li><a href="/en-vivo/sala/{esc(v["slug"])}/">{esc(v["nombre"])}</a>'
                f'{(" · " + esc(dire)) if dire else ""}{cuenta}</li>')
    orden = lambda v: _normalizar(v["nombre"])
    con = sorted((v for v in salas if v.get("n")), key=orden)
    sin = sorted((v for v in salas if not v.get("n")), key=orden)
    cuerpo = ""
    if con:
        cuerpo += ('<h2>Con funciones anunciadas</h2>'
                   f'<ul class="salas-lista" style="line-height:1.8">{"".join(fila(v) for v in con)}</ul>')
    if sin:
        cuerpo += ('<h2 style="margin-top:28px">Sin funciones anunciadas por ahora</h2>'
                   f'<ul class="salas-lista" style="line-height:1.8">{"".join(fila(v) for v in sin)}</ul>')
    total = len(salas)
    page_url = "https://movete.info/en-vivo/sala/"
    accesos = ('<p class="home-lead">Teatros, centros culturales, bares con música en vivo y espacios '
               f'del Gran La Plata: {total} salas, cada una con su cartelera, dirección y mapa.</p>'
               '\n      <p class="venue-social"><a href="/mapa/">Ver en el mapa →</a> · '
               '<a href="/en-vivo/hoy/">Qué hay hoy</a> · <a href="/en-vivo/city-bell/">City Bell y Gonnet</a></p>')
    schema = schema_migas(list(MIGAS_BASE) + [("Salas", page_url)])
    return PLANTILLA_VENUE.format(
        page_title=esc("Salas de teatro y espacios culturales de La Plata · MoVeTe"),
        page_description=esc(recortar_desc(
            f"Las {total} salas de teatro, centros culturales y espacios de música en vivo de La Plata, "
            "con su cartelera, dirección y próximas funciones.")),
        page_url=esc(page_url),
        og_image="https://movete.info/assets/images/og-image.png",
        bloque_schema=schema,
        eyebrow="La Plata · Directorio",
        h1="Salas y espacios culturales de La Plata",
        bloque_mapa=accesos,
        titulo_agenda="Todas las salas",
        bloque_eventos=cuerpo,
        anio=jueves.year,
    )


def render_pagina_lo_que_se_viene(eventos: list[dict], jueves: date) -> str:
    """Página evergreen con TODOS los grandes shows anunciados (venues masivos,
    fechas futuras): /en-vivo/lo-que-se-viene/. Imán de SEO para 'recitales La Plata'."""
    cuerpo = render_lo_que_se_viene(eventos, jueves)
    futuros = [
        ev for ev in eventos
        if ev.get("fecha") and not en_esta_semana(ev["fecha"], jueves)
        and venue_masivo(evento_lugar(ev))
    ]
    futuros.sort(key=lambda e: e.get("fecha", ""))
    page_url = "https://movete.info/en-vivo/lo-que-se-viene/"
    schema = render_schema_listado(futuros, "Lo que se viene en La Plata", page_url)
    return PLANTILLA_VENUE.format(
        page_title=esc("Grandes shows y recitales en La Plata · Próximas fechas · MoVeTe"),
        page_description=esc(
            "Todos los grandes shows y recitales anunciados en La Plata: Hipódromo, "
            "Teatro Argentino, Estadio Único y más. Fechas, artistas y cómo llegar."
        ),
        page_url=esc(page_url),
        og_image="https://movete.info/assets/images/og-image.png",
        bloque_schema=schema,
        eyebrow=esc("La Plata · Grandes shows anunciados"),
        h1=esc("Lo que se viene en La Plata"),
        bloque_mapa="",
        titulo_agenda=esc("Próximos grandes shows"),
        bloque_eventos=cuerpo,
        anio=jueves.year,
    )


def completar_imagen_de_sala(eventos: list[dict]) -> int:
    """A los eventos sin imagen les pone la imagen por defecto de su sala, si tiene."""
    n = 0
    for ev in eventos:
        if str(ev.get("imagen") or "").strip():
            continue
        sala = venue_canonico(str(ev.get("lugar") or ""))
        imagen = venue_imagen(sala["slug"]) if sala else ""
        if imagen:
            ev["imagen"] = imagen
            n += 1
    return n


def datos_widget(eventos: list[dict], hoy: date, directorio: list[dict] | None = None) -> dict:
    """Datos de la cartelera insertable (/widget/): funciones de hoy en adelante.

    Lo lee /widget/ (un iframe que otros sitios pegan en su página). Claves
    cortas para que pese poco: t título, f fecha ISO, s sala, ss slug de la
    sala (vacío si no está en el catálogo), c rubro, u página de la obra en
    movete.info, i afiche, g 'gratis'/'gorra'/'', n 1 si es del under (es_under).
    """
    salida = []
    for ev in normalizar_categorias(eventos):
        if ev.get("categoria") == "cine" or not ev.get("fecha"):
            continue
        try:
            f = parse_fecha(ev["fecha"])
        except Exception:
            continue
        if f.date() < hoy:
            continue
        oslug = obra_slug(ev)
        oslug = _ALIAS_OBRA.get(oslug, oslug)
        vc = venue_canonico(evento_lugar(ev))
        salida.append({
            "t": _sin_gritos(evento_titulo(ev)),
            "f": f.strftime("%Y-%m-%dT%H:%M"),
            "s": vc["nombre"] if vc else venue_info(evento_lugar(ev))["nombre"],
            "ss": vc["slug"] if vc else "",
            "c": ev.get("categoria") or "otros",
            "u": f"/en-vivo/obra/{oslug}/" if oslug else "/en-vivo/",
            "i": ev.get("imagen") or "",
            "g": modo_gratis(ev),
            "n": 1 if es_under(ev) else 0,
        })
    salida.sort(key=lambda e: (e["f"], e["t"]))
    salas = sorted({(e["ss"], e["s"]) for e in salida if e["ss"]}, key=lambda x: x[1].lower())
    return {"generado": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "salas": [{"slug": a, "nombre": b} for a, b in salas],
            # Todas las salas con página, tengan o no funciones: las usa el
            # buscador de la cartelera ("metro" -> Teatro Metro).
            "directorio": directorio or [],
            "eventos": salida}


def escribir_datos_widget(eventos: list[dict], root: Path, hoy: date,
                          directorio: list[dict] | None = None) -> int:
    destino = root / "widget" / "eventos.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    datos = datos_widget(eventos, hoy, directorio)
    destino.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
    return len(datos["eventos"])


def generar(eventos_json_path: str, output_dir: str, hoy: date | None = None,
            solo_fechada: bool = False, hoy_real: date | None = None,
            afiches_dir: str | Path | None = None, sin_fechada: bool = False) -> dict:
    """Genera En Vivo.

    solo_fechada: escribe UNICAMENTE la edicion fechada (/en-vivo/<jueves>/) y
    regenera el sitemap. No toca la portada de En Vivo, las categorias, las
    salas ni las obras. Es la pre-edicion del martes: la semana que viene sale
    como URL propia para que Google la descubra antes, sin pisar la edicion
    vigente que sigue en pie hasta el miercoles.

    sin_fechada: lo contrario. Actualiza todo (portada de En Vivo, rubros,
    salas, obras, hoy y finde, sitemap) MENOS la edicion fechada vigente. Es la
    pasada intermedia del martes y del domingo: entran los shows nuevos sin
    reescribir /en-vivo/<jueves>/, que queda como la publico el jueves (si no,
    perderia los dias que ya pasaron, porque el scraper descarta lo pasado).

    afiches_dir: si viene, las imagenes se bajan una vez, se achican a WebP y
    se sirven desde /assets/afiches/ (ver imagenes.py). Sin el, URLs originales.
    """
    eventos, generado = cargar_eventos(eventos_json_path)
    completar_imagen_de_sala(eventos)
    resumen_afiches = localizar_imagenes(eventos, afiches_dir) if afiches_dir else None
    _ALIAS_OBRA.clear()
    _ALIAS_OBRA.update(calcular_alias_obras(normalizar_categorias(eventos)))
    jueves = jueves_de_edicion(hoy or date.today())
    # Las paginas vigentes (portada de En Vivo y rubros) muestran de hoy a 7
    # dias, como el mapa y la portada del sitio. La edicion fechada no: es
    # jueves a miercoles.
    desde = ventana_vigente(jueves, hoy_real)
    html_doc, info = render_html(eventos, generado, hoy=hoy, desde=desde)

    eventos_semana = [
        e for e in normalizar_categorias(eventos)
        if e.get("categoria") != "cine" and e.get("fecha")
    ]
    cuentas = contar_categorias_semana(eventos_semana, desde)

    out = Path(output_dir)
    slug_dir = out / info["slug"]
    if not sin_fechada:
        slug_dir.mkdir(parents=True, exist_ok=True)

    archive_index = slug_dir / "index.html"
    current_index = out / "index.html"

    # En las ediciones archivadas va un enlace a la edición vigente, para que
    # quien caiga en una vieja pase a la de esta semana. En la vigente no va.
    banner = (
        '<div class="edicion-vigente-bar">'
        '<a href="/en-vivo/">Ver la edición de esta semana →</a>'
        '</div>'
    )
    # La edicion archivada se re-renderiza con su propio canonical: es una URL
    # permanente y tiene que poder indexarse por si misma.
    html_archivo_doc, _ = render_html(
        eventos, generado, hoy=hoy,
        page_url=f"https://movete.info/en-vivo/{info['slug']}/",
    )
    html_archivo = html_archivo_doc.replace('<main>', f'<main>\n  {banner}', 1)

    if not sin_fechada:
        archive_index.write_text(html_archivo, encoding="utf-8")
    # Hoy y finde se escriben en todas las corridas, también en la
    # pre-edición del martes: usan la fecha real, no la de la edición.
    escribir_paginas_agenda(eventos, out, hoy_real)
    if solo_fechada:
        generar_sitemap(out)
        return {**info, "salida_archivo": str(archive_index), "solo_fechada": True,
                "afiches": resumen_afiches}
    current_index.write_text(html_doc, encoding="utf-8")

    salidas_categoria = []
    for categoria in CATEGORY_ORDER:
        if cuentas.get(categoria, 0) > 0 or categoria == "stand-up":
            categoria_html, _ = render_html(
                eventos,
                generado,
                hoy=hoy,
                categoria=categoria,
                desde=desde,
            )
        else:
            categoria_html = _pagina_categoria_vacia(categoria, jueves)
        categoria_index = out / categoria / "index.html"
        categoria_index.parent.mkdir(parents=True, exist_ok=True)
        categoria_index.write_text(categoria_html, encoding="utf-8")
        salidas_categoria.append(str(categoria_index))

    legacy_dir = out / "actividades"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    (legacy_dir / "index.html").write_text(
        """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="robots" content="noindex">
  <meta http-equiv="refresh" content="0; url=/en-vivo/otros/">
  <link rel="canonical" href="https://movete.info/en-vivo/otros/">
  <title>Otros en La Plata · MoVeTe</title>
</head>
<body><p><a href="/en-vivo/otros/">Ver Otros en MoVeTe</a></p></body>
</html>
""",
        encoding="utf-8",
    )

    # Páginas por sala (evergreen): agrupar todos los eventos futuros por venue
    # del catálogo. Las salas no cataloguadas o genéricas ('La Plata') no generan página.
    eventos_fichas = eventos_para_fichas(normalizar_categorias(eventos), viernes_de_ventana(desde))
    eventos_por_sala: dict[str, dict] = {}
    for ev in eventos_fichas:
        if ev.get("categoria") == "cine" or not ev.get("fecha"):
            continue
        vc = venue_canonico(evento_lugar(ev))
        if not vc:
            continue
        entrada = eventos_por_sala.setdefault(vc["slug"], {"venue": vc, "eventos": []})
        entrada["eventos"].append(ev)

    # Páginas por obra/show: agrupa todas las funciones futuras por título.
    eventos_por_obra: dict[str, list[dict]] = defaultdict(list)
    for ev in eventos_fichas:
        oslug = obra_slug(ev)
        if oslug:
            eventos_por_obra[oslug].append(ev)
    obra_root = out / "obra"
    salidas_obra = []
    titulos_por_slug: dict[str, str] = {}
    for ev in eventos_fichas:
        base = _obra_slug_base(ev)
        if base and base not in titulos_por_slug:
            titulos_por_slug[base] = evento_titulo(ev)
    idx_reco = indice_recomendaciones(eventos_por_obra, titulos_por_slug)
    for oslug, evs in eventos_por_obra.items():
        evs = sorted(evs, key=lambda e: e.get("fecha", ""))
        destino = obra_root / oslug / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            render_pagina_obra(oslug, evs, jueves,
                               titulo_principal=titulos_por_slug.get(oslug, ""),
                               recomendados=render_recomendaciones(
                                   elegir_recomendaciones(oslug, idx_reco))),
            encoding="utf-8")
        salidas_obra.append(str(destino))
    # Variantes del mismo show: la URL sigue existiendo, sin indexar, y manda
    # a la página principal.
    alias_total: dict[str, str] = dict(_ALIAS_OBRA)
    for variante, principal in _ALIAS_OBRA.items():
        destino = obra_root / variante / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            render_pagina_obra(variante, [], jueves,
                               titulo_viejo=titulos_por_slug.get(variante, ""),
                               alias_de=principal),
            encoding="utf-8")
    # Próximas obras por categoría, para "parecido" en las páginas de shows pasados.
    proximas_por_cat: dict[str, list[dict]] = defaultdict(list)
    for oslug, evs in sorted(eventos_por_obra.items(), key=lambda kv: min(e.get("fecha", "") for e in kv[1])):
        primera = min(evs, key=lambda e: e.get("fecha", ""))
        proximas_por_cat[primera.get("categoria", "otros")].append({
            "slug": oslug, "titulo": _sin_gritos(titulos_por_slug.get(oslug) or evento_titulo(primera)),
            "cuando": _fecha_corta(primera), "sala": venue_info(evento_lugar(primera))["nombre"]})
    # Obras sin funciones: un año indexadas con "la última vez" (ver
    # DIAS_OBRA_PASADA_INDEXADA); después, o si no hay datos, noindex (no 404).
    anteriores_por_sala: dict[str, list[dict]] = defaultdict(list)
    if obra_root.is_dir():
        existentes = {d.name for d in obra_root.iterdir() if (d / "index.html").exists()}
        for d in sorted(obra_root.iterdir()):
            idx = d / "index.html"
            if (d.is_dir() and d.name not in eventos_por_obra
                    and d.name not in _ALIAS_OBRA and idx.exists()):
                texto = idx.read_text(encoding="utf-8")
                m = re.search(r"<h1>(.*?)</h1>", texto, re.S)
                viejo = html.unescape(m.group(1).strip()) if m else ""
                principal = principal_existente(d.name, existentes)
                if principal:
                    alias_total[d.name] = principal
                ultima = {} if principal else leer_ultima(texto)
                idx.write_text(render_pagina_obra(
                    d.name, [], jueves, viejo, alias_de=principal, ultima=ultima,
                    parecidos=proximas_por_cat.get(ultima.get("categoria", ""), [])[:6]),
                    encoding="utf-8")
                if (ultima.get("sala_slug") and ultima.get("fecha")
                        and (jueves - date.fromisoformat(ultima["fecha"][:10])).days
                        <= DIAS_OBRA_PASADA_INDEXADA):
                    anteriores_por_sala[ultima["sala_slug"]].append({
                        "slug": d.name, "fecha": ultima["fecha"][:10],
                        "categoria": ultima.get("categoria") or "",
                        "titulo": _sin_gritos(viejo or ultima.get("titulo") or d.name)})
    for lista in anteriores_por_sala.values():
        lista.sort(key=lambda a: a["fecha"], reverse=True)

    # Páginas por sala (evergreen): se escriben después de las obras para
    # poder enlazar los shows que ya no tienen funciones.

    salidas_venue = []
    sala_root = out / "sala"
    catalogo = {}
    for nombre, *_ in list(VENUES_MASIVOS.values()) + list(VENUES_DIRECCIONES.values()):
        vc = venue_canonico(nombre)
        if vc:
            catalogo.setdefault(vc["slug"], vc)
    # Solo se enlazan entre sí las salas que tienen página.
    con_pagina = [v for s, v in catalogo.items()
                  if s in eventos_por_sala or (sala_root / s / "index.html").exists()]
    for slug, data in eventos_por_sala.items():
        evs = sorted(data["eventos"], key=lambda e: e.get("fecha", ""))
        pagina = render_pagina_venue(data["venue"], evs, jueves,
                                     anteriores_por_sala.get(slug, [])[:40], con_pagina)
        destino = sala_root / slug / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(pagina, encoding="utf-8")
        salidas_venue.append(str(destino))

    # Salas que ya tenían página pero esta semana no traen eventos: se
    # regeneran vacías. Si no, la página vieja queda con funciones pasadas
    # (y Google la sigue mostrando con un título que ya no es verdad).
    if sala_root.is_dir():
        for d in sorted(sala_root.iterdir()):
            if d.is_dir() and d.name not in eventos_por_sala and d.name in catalogo:
                (d / "index.html").write_text(
                    render_pagina_venue(catalogo[d.name], [], jueves,
                                        anteriores_por_sala.get(d.name, [])[:40], con_pagina), encoding="utf-8")

    # Directorio de salas: /en-vivo/sala/
    salas_idx = []
    if sala_root.is_dir():
        for d in sorted(sala_root.iterdir()):
            if not (d.is_dir() and (d / "index.html").exists()):
                continue
            v = (eventos_por_sala.get(d.name) or {}).get("venue") or catalogo.get(d.name)
            if not v:
                continue
            salas_idx.append({"slug": d.name, "nombre": v["nombre"], "direccion": v.get("direccion", ""),
                              "n": len((eventos_por_sala.get(d.name) or {}).get("eventos", []))})
        (sala_root / "index.html").write_text(render_indice_salas(salas_idx, jueves), encoding="utf-8")

    # Página evergreen "Lo que se viene" (grandes shows anticipados)
    lqsv_dir = out / "lo-que-se-viene"
    lqsv_dir.mkdir(parents=True, exist_ok=True)
    (lqsv_dir / "index.html").write_text(
        render_pagina_lo_que_se_viene(normalizar_categorias(eventos), jueves),
        encoding="utf-8",
    )

    n_widget = escribir_datos_widget(eventos, out.parent, hoy_real or hoy_argentina(), [
        {"slug": s["slug"], "nombre": s["nombre"], "direccion": s["direccion"] or ""} for s in salas_idx])
    print(f"[widget] {n_widget} funciones en /widget/eventos.json")

    n_alias = escribir_redirects_alias(out.parent, alias_total)
    n_retiradas = retirar_ediciones_viejas(out.parent, jueves)
    print(f"[indice] {n_alias} alias con 301, {n_retiradas} ediciones viejas pasadas a noindex")
    escribir_archivo(out, jueves)
    generar_sitemap(out)

    return {
        **info,
        "salida_actual": str(current_index),
        "salida_archivo": str(archive_index),
        "salidas_categoria": salidas_categoria,
        "salidas_venue": salidas_venue,
        "salidas_obra": len(salidas_obra),
        "afiches": resumen_afiches,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera En Vivo para MoVeTe")
    parser.add_argument("--eventos", default="eventos.json")
    parser.add_argument("--output", default="../Movete-info/en-vivo")
    parser.add_argument("--hoy", default=None,
                        help="Fecha YYYY-MM-DD que se toma como 'hoy' (pre-edicion: el proximo jueves)")
    parser.add_argument("--solo-fechada", action="store_true",
                        help="Escribe solo /en-vivo/<jueves>/ y el sitemap")
    parser.add_argument("--sin-fechada", action="store_true",
                        help="Actualiza todo menos /en-vivo/<jueves>/ (pasadas del martes y domingo)")
    parser.add_argument("--afiches", default=None,
                        help="Carpeta de copias livianas de imagenes (default: <output>/../assets/afiches)")
    parser.add_argument("--sin-afiches", action="store_true",
                        help="No bajar ni achicar imagenes: usar las URLs originales")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    hoy = date.fromisoformat(args.hoy) if args.hoy else None
    afiches = None if args.sin_afiches else (
        args.afiches or Path(args.output).parent / "assets" / "afiches")
    if args.solo_fechada and args.sin_fechada:
        raise SystemExit("--solo-fechada y --sin-fechada no van juntos")
    info = generar(args.eventos, args.output, hoy=hoy, solo_fechada=args.solo_fechada,
                   afiches_dir=afiches, sin_fechada=args.sin_fechada)
    print(json.dumps(info, ensure_ascii=False, indent=2))


# Invitación al newsletter: una línea chica, sin cartel (pedido de Tres,
# 23/12/2026). Los estilos (.nl-linea) están en movete.css de movete-info. El
# mismo bloque va en la portada, En Vivo, cine y mapa: cambiarlo en todos.
INVITACION = """    <aside class="nl-linea" aria-label="Newsletter">
      <form action="https://buttondown.com/api/emails/embed-subscribe/MoVeTe" method="post" target="_blank">
        <label for="nl-email">¿Te contamos por mail qué hay para hacer cada semana?</label>
        <span class="nl-campo">
          <input id="nl-email" type="email" name="email" required placeholder="tu@mail.com" autocomplete="email">
          <button type="submit">Sumarme</button>
        </span>
        <input type="hidden" name="embed" value="1">
      </form>
      <p>Te llega uno para confirmar y después uno solo por semana, los jueves. También podés <a href="https://www.google.com/preferences/favorites?q=movete.info" target="_blank" rel="noopener" data-favoritos>agregarnos a tus favoritos de Google</a>.</p>
    </aside>
"""

PLANTILLA = """<!doctype html>
<html lang="es-AR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{page_title}</title>
  <meta name="description" content="{page_description}">
  <link rel="canonical" href="{page_url}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="MoVeTe">
  <meta property="og:title" content="{page_title}">
  <meta property="og:description" content="{page_description}">
  <meta property="og:url" content="{page_url}">
  <meta property="og:image" content="{og_image}">
  <meta name="twitter:card" content="summary_large_image">
  {bloque_schema}
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="icon" href="/favicon.ico" sizes="32x32">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#ece3c6" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#1a1611" media="(prefers-color-scheme: dark)">
  <link rel="stylesheet" href="/assets/css/movete.css">
</head>
<body id="top">
  <header class="site-header">
    <a class="brand" href="/">MoVeTe<span>●</span></a>
    <nav class="site-nav" aria-label="Secciones principales">
      <a href="/">Inicio</a>
      <a href="/cine/">Cine</a>
      <a href="/en-vivo/" aria-current="page">En vivo</a>
      <a href="/mapa/">Mapa</a>
    </nav>
  </header>

  <nav id="categorias" class="pill-row filter-bar edition-filters sticky-category-nav" aria-label="Categorías de la cartelera">
    {category_nav}
  </nav>

  <main>
    <section class="hero compact">
      <p class="eyebrow">{eyebrow}</p>
      <h1>{h1}</h1>
      <p class="lead">{page_intro}</p>
    </section>

    <section class="ad-box sponsor-card">
      <div class="sponsor-kicker">
        <img class="sponsor-logo" src="/assets/images/tres-empanadas-comedia.png" alt="Tres Empanadas Comedia" width="36" height="36" decoding="async">
        <p class="ad-label">Espacio promocional</p>
      </div>
      <h2>Tres Empanadas Comedia</h2>
      <p>Stand up en La Plata. Shows a la gorra, todos los jueves y viernes.</p>
      <a class="button small" href="https://tresempanadas.com.ar/reservas/?utm_source=movete&amp;utm_medium=en-vivo&amp;utm_campaign=sponsor">Reservar lugar</a>
      <a class="sponsor-sublink" href="https://tresempanadas.com.ar/cursos/?utm_source=movete&amp;utm_medium=en-vivo&amp;utm_campaign=sponsor">Taller de stand up los jueves →</a>
    </section>

    {bloque_destacado}

    <div class="section-shortcuts" aria-label="Saltos de la edición">
      <a href="#esta-semana">Esta semana</a>
      <a href="#lo-que-se-viene">Lo que viene</a>
    </div>

    <section id="esta-semana" class="section">
      <p class="eyebrow">Próximos 7 días · {rango}</p>
      <h2>Qué hay esta semana en La Plata</h2>
      {bloque_semana}
    </section>

    <section id="lo-que-se-viene" class="section">
      <p class="eyebrow">Anticipadas</p>
      <h2>Lo que viene</h2>
      {bloque_futuro}
      <p class="mas-shows"><a href="/en-vivo/lo-que-se-viene/">Ver todos los grandes shows anunciados en La Plata →</a></p>
    </section>

    {bloque_antiheroes}

    <section class="card">
      <p class="tag">También en MoVeTe</p>
      <h2>Cartelera de cine</h2>
      <a href="/cine/">Ver cartelera de cine →</a>
    </section>

<!--INVITACION-->    <p class="site-notice">La info puede cambiar. Confirmá horarios y disponibilidad con cada sala o espacio; reservá o sacá entradas según corresponda.</p>
  </main>

  <footer class="site-footer">
    <p class="footer-line">
      <span class="footer-brand">MoVeTe<span>.</span></span>
      <span aria-hidden="true">·</span>
      <span>La Plata</span>
      <span aria-hidden="true">·</span>
      <span>{anio}</span>
      <span aria-hidden="true">·</span>
      <a href="/en-vivo/archivo/">Archivo</a>
      <span aria-hidden="true">·</span>
      <button class="footer-share" type="button" data-share-page title="Avisá que existimos por WhatsApp" aria-label="Avisá que existimos por WhatsApp">Avisá que existimos <img class="share-icon" src="/assets/icons/whatsapp.svg" alt=""></button>
    </p>
  </footer>
  <script src="/assets/js/movete.js" defer></script>
  <script src="/assets/js/movete-acciones.js" defer></script>
</body>
</html>
""".replace("<!--INVITACION-->", INVITACION)


PLANTILLA_VENUE = """<!doctype html>
<html lang="es-AR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{page_title}</title>
  <meta name="description" content="{page_description}">
  <link rel="canonical" href="{page_url}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="MoVeTe">
  <meta property="og:title" content="{page_title}">
  <meta property="og:description" content="{page_description}">
  <meta property="og:url" content="{page_url}">
  <meta property="og:image" content="{og_image}">
  <meta name="twitter:card" content="summary_large_image">
  {bloque_schema}
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
  <link rel="icon" href="/favicon.ico" sizes="32x32">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#ece3c6" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#1a1611" media="(prefers-color-scheme: dark)">
  <link rel="stylesheet" href="/assets/css/movete.css">
</head>
<body id="top">
  <header class="site-header">
    <a class="brand" href="/">MoVeTe<span>●</span></a>
    <nav class="site-nav" aria-label="Secciones principales">
      <a href="/">Inicio</a>
      <a href="/cine/">Cine</a>
      <a href="/en-vivo/" aria-current="page">En vivo</a>
      <a href="/mapa/">Mapa</a>
    </nav>
  </header>

  <main>
    <section class="hero compact">
      <p class="eyebrow">{eyebrow}</p>
      <h1>{h1}</h1>
      {bloque_mapa}
    </section>

    <section class="section">
      <h2>{titulo_agenda}</h2>
      {bloque_eventos}
    </section>

<!--INVITACION-->    <p class="site-notice">La info puede cambiar. Confirmá horarios y disponibilidad con la sala.</p>
    <p style="margin-top:24px"><a href="/en-vivo/">← Volver a la cartelera de En Vivo</a></p>
  </main>

  <footer class="site-footer">
    <p class="footer-line">
      <span class="footer-brand">MoVeTe<span>.</span></span>
      <span aria-hidden="true">·</span>
      <span>La Plata</span>
      <span aria-hidden="true">·</span>
      <span>{anio}</span>
      <span aria-hidden="true">·</span>
      <a href="/en-vivo/archivo/">Archivo</a>
    </p>
  </footer>
  <script src="/assets/js/movete.js" defer></script>
  <script src="/assets/js/movete-acciones.js" defer></script>
</body>
</html>
""".replace("<!--INVITACION-->", INVITACION)


if __name__ == "__main__":
    main()
