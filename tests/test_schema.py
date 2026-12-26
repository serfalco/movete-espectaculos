"""Datos estructurados: tipo de evento, localidad, entradas, listados y salas."""
import json
import re
from datetime import date

import generar_edicion as ge

HOY = date(2026, 11, 19)


def ev(**k):
    base = {"titulo": "Show X", "fecha": "2026-11-20 21:30:00", "lugar": "Teatro Abierto",
            "categoria": "teatro", "url": "https://www.passline.com/x", "fuente": "passline"}
    base.update(k)
    return base


def ld(html):
    return [json.loads(m) for m in
            re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


def test_localidad_real():
    casos = {
        "Av. Montevideo y 11, Berisso": ("Av. Montevideo y 11", "Berisso"),
        "Diagonal 93 N° 52, City Bell, La Plata": ("Diagonal 93 N° 52", "City Bell"),
        "Av. 511 y Centenario, La Plata, Buenos Aires": ("Av. 511 y Centenario", "La Plata"),
        "Calle 42 N° 555, La Plata, La Plata": ("Calle 42 N° 555", "La Plata"),
        "Av. Almirante Brown y Diagonal 74, Punta Lara": (
            "Av. Almirante Brown y Diagonal 74, Punta Lara", "Ensenada"),
        "Calle 43 N° 1349 esquina 22": ("Calle 43 N° 1349 esquina 22", "La Plata"),
        "Ubicación secreta, La Plata": (None, "La Plata"),
        "La Plata": (None, "La Plata"),
        "": (None, "La Plata"),
    }
    for direccion, (calle, localidad) in casos.items():
        addr = ge.postal_address(direccion)
        assert (addr.get("streetAddress"), addr["addressLocality"]) == (calle, localidad), direccion


def test_tipo_de_evento_por_rubro():
    for cat, tipo in (("musica", "MusicEvent"), ("teatro", "TheaterEvent"),
                      ("stand-up", "ComedyEvent"), ("ferias", "Event"), ("otros", "Event")):
        (d,) = ld(ge.render_schema_eventos([ev(categoria=cat)], como_lista=False))
        assert d["@type"] == tipo


def test_link_de_agenda_no_es_link_de_entradas():
    agenda = "https://www.quehaylp.com/evento/x"
    x = ge.campos_extra_schema(ev(url=agenda, lugar="Bar Suelto"), "Bar Suelto")
    assert "offers" not in x and "url" not in x["organizer"]
    x = ge.campos_extra_schema(ev(url=agenda, precio=5000, lugar="Bar Suelto"), "Bar Suelto")
    assert x["offers"] == {"@type": "Offer", "price": 5000, "priceCurrency": "ARS"}
    assert ge.campos_extra_schema(ev(), "Bar Suelto")["offers"]["url"] == "https://www.passline.com/x"


def test_pagina_de_obra_un_evento_por_funcion():
    una = ld(ge.render_pagina_obra("show-x", [ev()], HOY))[0]
    assert una["@type"] == "TheaterEvent" and una["@context"] == "https://schema.org"
    dos = ld(ge.render_pagina_obra("show-x", [ev(), ev(fecha="2026-11-21 21:30:00")], HOY))[0]
    assert [e["startDate"][:10] for e in dos] == ["2026-11-20", "2026-11-21"]


def test_leer_ultima_entiende_todos_los_formatos():
    eventos = [ev(), ev(fecha="2026-11-21 21:30:00")]
    for html in (ge.render_schema_eventos(eventos), ge.render_schema_eventos(eventos, como_lista=False),
                 ge.render_schema_eventos(eventos[1:], como_lista=False)):
        assert ge.leer_ultima(html)["fecha"] == "2026-11-21"


def test_listado_enlaza_sin_repetir_los_eventos():
    eventos = [ev(), ev(fecha="2026-11-21 21:30:00"), ev(titulo="Otro show")]
    pagina, migas = ld(ge.render_schema_listado(eventos, "Hoy", "https://movete.info/en-vivo/hoy/"))
    items = pagina["mainEntity"]["itemListElement"]
    assert [i["url"].split("/")[-2] for i in items] == ["show-x", "otro-show"]
    assert [i["position"] for i in items] == [1, 2]
    assert "startDate" not in json.dumps(pagina)
    assert migas["itemListElement"][-1]["name"] == "Hoy"


def test_sala_y_evento_comparten_identidad():
    venue = ge.venue_canonico("Tres Empanadas Comedia")
    funcion = ev(lugar="Tres Empanadas Comedia", categoria="stand-up")
    bloques = ld(ge.render_pagina_venue(venue, [funcion], HOY))
    sala = bloques[0]
    assert sala["@type"] == "ComedyClub"
    assert bloques[1]["itemListElement"][0]["item"]["location"]["@id"] == sala["@id"]


def test_edicion_fechada_nombra_su_semana():
    fechada, _ = ge.render_html([ev()], "", hoy=HOY, page_url="https://movete.info/en-vivo/2026-11-19/")
    vigente, _ = ge.render_html([ev()], "", hoy=HOY, desde=HOY)
    assert "<title>Espectáculos en La Plata del 19/11 al 25/11: teatro, música y más</title>" in fechada
    assert "<title>Espectáculos en La Plata esta semana: teatro, música y más</title>" in vigente


def test_show_fijo_llega_a_su_pagina_sin_pisar_a_la_fuente():
    viernes = date(2026, 11, 20)
    (fijo,) = ge.eventos_para_fichas([], viernes)
    assert fijo["fecha"].startswith("2026-11-20") and "destacado" not in fijo
    de_fuente = ev(lugar="Tres Empanadas Comedia", titulo="Sociedad Platense de Stand Up")
    assert ge.eventos_para_fichas([de_fuente], viernes) == [de_fuente]


def test_un_titulo_no_puede_cerrar_el_script():
    html = ge.render_schema_eventos([ev(titulo="X</script><script>alert(1)</script>")])
    assert html.count("</script>") == 1


def test_receso_de_tres_empanadas():
    # Cerrado el 1/1/2027: el listado no lo anuncia y su página dice el 8/1.
    assert ge.agregar_evento_fijo_stand_up([], date(2027, 1, 1)) == []
    (fijo,) = ge.eventos_para_fichas([], date(2027, 1, 1))
    assert fijo["fecha"] == "2027-01-08 21:30:00"
    html, info = ge.render_html([], "", hoy=date(2026, 12, 31), categoria="stand-up", desde=date(2026, 12, 31))
    assert info["esta_semana"] == 0 and "Sociedad Platense" not in html
