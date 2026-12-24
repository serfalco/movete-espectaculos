"""MoVeTe — Newsletter semanal automático.

Arma el aviso de la semana desde eventos.json (misma lógica que la edición) y
lo envía por la API de Buttondown. Pensado para correr en el workflow semanal,
después de generar el sitio. NO requiere intervención manual.

Uso:
    python generar_newsletter.py --eventos eventos.json          # arma y ENVÍA
    python generar_newsletter.py --eventos eventos.json --dry-run # solo imprime

La API key se lee de la variable de entorno BUTTONDOWN_API_KEY (en el workflow
viene del secret del repo). El estado del envío se controla con NEWSLETTER_STATUS
(por defecto 'about_to_send' = envía; poné 'draft' para dejarlo como borrador y
revisarlo en Buttondown antes de mandarlo).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import date

from edicion import jueves_de_edicion, en_esta_semana, etiqueta_rango, MESES_ABR, dia_de_salida, es_trasnoche, hora_trasnoche
from generar_edicion import (
    cargar_eventos,
    normalizar_categorias,
    parse_fecha,
    cat_label,
    evento_titulo,
    evento_lugar,
    elegir_destacado_under,
    evento_url,
    obra_slug,
    calcular_alias_obras,
    _ALIAS_OBRA,
    _hora,
    _sin_gritos,
)
from imagenes import nombre_local, URL_BASE as URL_AFICHES
from venues import venue_canonico, venue_masivo

BASE = "https://movete.info"
FAVORITOS_GOOGLE = "https://www.google.com/preferences/favorites?q=movete.info"
API = "https://api.buttondown.com/v1/emails"


def eventos_de_la_semana(eventos: list[dict], jueves: date) -> list[dict]:
    evs = [
        e for e in normalizar_categorias(eventos)
        if e.get("categoria") != "cine" and e.get("fecha")
        and en_esta_semana(e["fecha"], jueves)
    ]
    evs.sort(key=lambda e: e.get("fecha", ""))
    return evs


DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

# Rubros del mail, en orden: (categorias que entran, titulo, cuantos).
RUBROS = [
    (("teatro", "impro"), "🎭 Teatro", 4),
    (("musica",), "🎵 Música", 4),
    (("stand-up", "humor"), "😂 Stand up", 3),
    (("danza", "infantil"), "💃 Danza e infantil", 2),
]
TITULOS_VACIOS = {"sin datos", "sin titulo", "sin título", "evento"}
FUENTES_CON_ENTRADAS = ("livepass", "passline", "plateauno", "eventbrite")


def _puntaje(ev: dict) -> int:
    """Que tan 'para recomendar' es un evento. Sala grande, entradas a la
    venta, fin de semana e imagen suman; no es un ranking editorial, solo
    evita que el mail se llene con lo primero que cae en la semana."""
    p = 0
    if venue_masivo(evento_lugar(ev)):
        p += 3
    if ev.get("fuente") in FUENTES_CON_ENTRADAS:
        p += 2
    if ev.get("imagen"):
        p += 1
    if dia_de_salida(ev["fecha"]).weekday() in (4, 5, 6):  # vie, sab, dom
        p += 2
    return p


def _elegir(candidatos: list[dict], n: int) -> list[dict]:
    """Los n mejores, sin repetir titulo ni sala y repartidos entre dias.

    Una sola funcion por sala en cada rubro: sin eso un teatro grande con
    mucha programacion (o el mismo show cargado con dos titulos) ocupa todo.
    """
    elegidos: list[dict] = []
    titulos: set[str] = set()
    salas: set[str] = set()
    por_dia: dict[str, int] = {}
    # Titulos de relleno que algunas fuentes publican cuando no tienen nombre.
    candidatos = [e for e in candidatos
                  if evento_titulo(e).strip().casefold() not in TITULOS_VACIOS]
    pool = sorted(candidatos, key=lambda e: (-_puntaje(e), e["fecha"]))
    while pool and len(elegidos) < n:
        mejor = max(
            pool,
            key=lambda e: _puntaje(e) - 2 * por_dia.get(dia_de_salida(e["fecha"]), 0),
        )
        pool.remove(mejor)
        t = evento_titulo(mejor).casefold().strip()
        vc = venue_canonico(evento_lugar(mejor))
        sala = vc["slug"] if vc else evento_lugar(mejor).casefold().strip()
        if t in titulos or sala in salas:
            continue
        titulos.add(t)
        salas.add(sala)
        dia = dia_de_salida(mejor["fecha"])
        por_dia[dia] = por_dia.get(dia, 0) + 1
        elegidos.append(mejor)
    return sorted(elegidos, key=lambda e: e["fecha"])


# --- Diseño del mail -------------------------------------------------------
# HTML con estilos en línea y tablas: es lo único que Gmail, Apple Mail y
# Outlook respetan. Antes iba en markdown y Buttondown pegaba las líneas de
# cada rubro en un solo párrafo ("Vie 30 · A — Sala · Sáb 31 · B — ...").
# Pensado para leer en el celular (pedido de Tres, 23/12/2026): una carta corta
# con letra chica y amigable. Sin carteles: nada de bloques oscuros, botones
# ni mayúsculas; los links son texto.
TINTA = "#1a1611"
FONDO = "#fbf7ea"
ACENTO = "#b23529"
GRIS = "#6b654c"
LINEA = "#e9e2cb"
SUAVE = "#f1ead2"
SANS = "-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"
# El mail se abre en Buttondown tal cual: sin esta marca lo pasa por markdown.
MODO_HTML = "<!-- buttondown-editor-mode: plaintext -->"


def _e(s: object) -> str:
    return html.escape(str(s or ""), quote=True)


def _link(ev: dict) -> str:
    oslug = obra_slug(ev)
    if oslug:
        return f"{BASE}/en-vivo/obra/{oslug}/"
    return evento_url(ev) or f"{BASE}/en-vivo/"


def _imagen(ev: dict) -> str:
    """Solo la copia liviana de movete.info (la que genera la edición en
    ../Movete-info/assets/afiches; se cambia con MOVETE_AFICHES_DIR). Sin
    copia no va imagen: la original puede pesar varios MB o no cargar."""
    url = str(ev.get("imagen") or "").strip()
    if not url.startswith(("http://", "https://")):
        return ""
    if url.startswith(BASE):
        return url
    carpeta = (os.environ.get("MOVETE_AFICHES_DIR", "").strip()
               or os.path.join("..", "Movete-info", "assets", "afiches"))
    if os.path.exists(os.path.join(carpeta, nombre_local(url))):
        return URL_AFICHES + nombre_local(url)
    return ""


EMOJI_CAT = {"teatro": "🎭", "impro": "🎭", "musica": "🎵", "stand-up": "😂",
             "humor": "😂", "danza": "💃", "infantil": "🧸"}


def _cuando(ev: dict) -> str:
    f = dia_de_salida(ev["fecha"])
    h = _hora(ev)
    txt = f"{DIAS_CORTOS[f.weekday()]} {f.day}"
    if es_trasnoche(ev["fecha"]):
        return f"Noche del {txt} · desde {hora_trasnoche(ev['fecha'])}"
    return f"{txt} · {h} h" if h else txt


def _enlace(texto: str, url: str) -> str:
    return (f'<a href="{_e(url)}" style="color:{ACENTO};text-decoration:underline">'
            f'{_e(texto)}</a>')


def _miniatura(ev: dict, url: str, lado: int) -> str:
    """Afiche chico o, si no hay, un cuadradito claro con el emoji del rubro:
    así todos los títulos quedan alineados."""
    img = _imagen(ev)
    if img:
        return (f'<a href="{_e(url)}"><img src="{_e(img)}" width="{lado}" alt="" '
                f'style="display:block;width:{lado}px;height:auto;border-radius:8px;border:0"></a>')
    emoji = EMOJI_CAT.get(ev.get("categoria") or "", "✨")
    return (f'<div style="width:{lado}px;height:{lado}px;line-height:{lado}px;background:{SUAVE};'
            f'border-radius:8px;text-align:center;font-size:18px">{emoji}</div>')


def _fila_evento(ev: dict, lado: int = 44) -> str:
    url = _link(ev)
    return (
        f'<tr><td width="{lado}" valign="top" style="padding:7px 10px 7px 0">'
        f'{_miniatura(ev, url, lado)}</td>'
        f'<td valign="top" style="padding:7px 0;font-family:{SANS};font-size:12px;'
        f'line-height:1.4;color:{GRIS}">'
        f'<a href="{_e(url)}" style="font-size:13px;font-weight:600;word-break:break-word;'
        f'color:{TINTA};text-decoration:none">{_e(_sin_gritos(evento_titulo(ev)))}</a>'
        f'<br>{_e(_cuando(ev))} · {_e(evento_lugar(ev))}</td></tr>'
    )


def _bloque(titulo: str, filas: str) -> str:
    return (
        f'<tr><td style="padding:14px 16px 0">'
        f'<div style="font-family:{SANS};font-size:13px;font-weight:600;color:{ACENTO};'
        f'padding-bottom:3px">{_e(titulo)}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'border="0">{filas}</table></td></tr>'
    )


_HREF_MOVETE = re.compile(r'href="(https://movete\.info[^"]*)"')


def _marcar_links(cuerpo: str, jueves: date) -> str:
    """Agrega utm_source=newsletter a los links a movete.info, para que el
    contador propio del sitio sepa que la visita vino del mail (las apps de
    correo no mandan de dónde salió el clic y caía como "directo")."""
    utm = f"utm_source=newsletter&amp;utm_medium=email&amp;utm_campaign=semana-{jueves.isoformat()}"

    def poner(m: re.Match) -> str:
        url = m.group(1)
        if "utm_source=" in url:
            return m.group(0)
        base, _, ancla = url.partition("#")
        base += ("&amp;" if "?" in base else "?") + utm
        return f'href="{base}' + (f"#{ancla}" if ancla else "") + '"'

    return _HREF_MOVETE.sub(poner, cuerpo)


def armar_email(eventos: list[dict], jueves: date) -> tuple[str, str]:
    rango = etiqueta_rango(jueves)
    # Mismos links que la edición: la variante de un título apunta a la
    # página principal de la obra (ver calcular_alias_obras).
    _ALIAS_OBRA.clear()
    _ALIAS_OBRA.update(calcular_alias_obras(normalizar_categorias(eventos)))
    semana = eventos_de_la_semana(eventos, jueves)
    destacado = elegir_destacado_under(
        [e for e in normalizar_categorias(eventos) if e.get("fecha")], jueves
    )

    subject = f"MoVeTe · Qué hacer en La Plata · semana {rango}"

    # Plantilla "classic": Buttondown no agrega el asunto gigante ni su propia
    # cabecera, así que el saludo con la semana va acá, una sola vez.
    filas = [
        f'<tr><td style="padding:14px 16px 0;font-family:{SANS};font-size:13px;'
        f'line-height:1.5;color:{TINTA}"><b>MoVeTe</b><br>'
        f'¡Hola! Te dejamos algunas ideas para salir en La Plata esta semana '
        f'(<span style="white-space:nowrap">{_e(rango)}</span>).</td></tr>'
    ]
    if destacado:
        filas.append(_bloque("⭐ Para no perderse", _fila_evento(destacado, 64)))

    for cats, titulo, n in RUBROS:
        elegidos = _elegir([e for e in semana if e.get("categoria") in cats], n)
        if elegidos:
            filas.append(_bloque(titulo, "".join(_fila_evento(e) for e in elegidos)))

    filas.append(
        f'<tr><td style="padding:16px 16px 0"><div style="border-top:1px solid {LINEA};'
        f'padding-top:12px;font-family:{SANS};font-size:12px;line-height:1.7;color:{GRIS}">'
        f'Hay mucho más en la web: '
        + _enlace("todo lo que hay en vivo", f"{BASE}/en-vivo/") + ", "
        + _enlace("el cine", f"{BASE}/cine/") + " y "
        + _enlace("los grandes shows que vienen", f"{BASE}/en-vivo/lo-que-se-viene/")
        + '.<br>Si te gusta MoVeTe, podés '
        + _enlace("agregarnos a tus favoritos de Google", FAVORITOS_GOOGLE)
        + '.<br>¡Que la pases lindo!</div></td></tr>'
    )
    filas.append(
        f'<tr><td style="padding:12px 16px 18px;font-family:{SANS};font-size:11px;'
        f'color:{GRIS}">Te escribimos los jueves. ¿No querés recibir más? '
        f'<a href="{{{{ unsubscribe_url }}}}" style="color:{GRIS}">Darte de baja</a></td></tr>'
    )

    cuerpo = (
        f'{MODO_HTML}\n'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="background:{FONDO}"><tr><td align="center" style="padding:0">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="max-width:480px;background:{FONDO}">'
        + "".join(filas) +
        '</table></td></tr></table>'
    )
    return subject, _marcar_links(cuerpo, jueves)


def _alertar(msg: str) -> None:
    """Deja el error en _alerta.txt: el último paso del workflow lo lee y pone
    la corrida en rojo, que es lo que hace que GitHub mande un mail. Un
    ::warning:: solo queda enterrado en Actions (así se perdió el envío del
    17/09/2026 sin que nadie se enterara)."""
    print(f"::warning::{msg}")
    ws = os.environ.get("GITHUB_WORKSPACE", "").strip()
    if not ws:
        return
    try:
        with open(os.path.join(ws, "_alerta.txt"), "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def enviar(subject: str, body: str) -> int:
    key = os.environ.get("BUTTONDOWN_API_KEY", "").strip()
    if not key:
        print("::warning::newsletter: falta BUTTONDOWN_API_KEY, no se envía")
        return 0
    status = os.environ.get("NEWSLETTER_STATUS", "about_to_send").strip() or "about_to_send"
    # "classic": el mail arranca directo con nuestro contenido, sin el asunto
    # gigante arriba que agrega la de siempre ("modern"); solo suma su pie.
    # "naked" es de un plan pago: el 24/12/2026 la API la rechazó y el mail
    # salió con la de siempre. Si esta tampoco se acepta, se reintenta con la
    # de siempre para que el mail salga igual.
    plantilla = os.environ.get("NEWSLETTER_TEMPLATE", "classic").strip() or "classic"
    codigo, detalle = _post(key, subject, body, status, plantilla)
    if codigo in (400, 402, 403) and plantilla != "modern":
        print(f"::warning::newsletter: la plantilla '{plantilla}' no se aceptó ({detalle}); va con la de siempre")
        codigo, detalle = _post(key, subject, body, status, None)
    if codigo and 200 <= codigo < 300:
        print(f"newsletter: enviado (status API {codigo}, estado '{status}')")
    elif codigo:
        _alertar(f"newsletter: la API respondió {codigo} - {detalle}")
    else:
        _alertar(f"newsletter: error enviando - {detalle}")
    return 0  # no corta el workflow; el aviso lo pone en rojo al final


def _post(key: str, subject: str, body: str, status: str,
          plantilla: str | None) -> tuple[int, str]:
    datos = {"subject": subject, "body": body, "status": status}
    if plantilla:
        datos["template"] = plantilla
    payload = json.dumps(datos).encode("utf-8")
    req = urllib.request.Request(
        API, data=payload, method="POST",
        headers={
            "Authorization": "Token " + key,
            "Content-Type": "application/json",
            # Buttondown exige este header para mandar mails por API
            # (status 'about_to_send'); sin él responde 400
            # "sending_requires_confirmation" y no sale nada.
            "X-Buttondown-Live-Dangerously": "true",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.read(400).decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def main() -> int:
    ap = argparse.ArgumentParser(description="Genera y envía el newsletter semanal de MoVeTe")
    ap.add_argument("--eventos", default="eventos.json")
    ap.add_argument("--dry-run", action="store_true", help="Solo imprime, no envía")
    args = ap.parse_args()

    try:  # consola de Windows suele ser cp1252 y rompe con emojis
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    eventos, _generado = cargar_eventos(args.eventos)
    jueves = jueves_de_edicion(date.today())
    subject, body = armar_email(eventos, jueves)

    if args.dry_run:
        print("=== SUBJECT ===")
        print(subject)
        print("\n=== BODY (html) ===")
        print(body)
        return 0

    return enviar(subject, body)


if __name__ == "__main__":
    sys.exit(main())
