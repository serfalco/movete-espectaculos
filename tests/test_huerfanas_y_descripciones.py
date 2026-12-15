from datetime import date
from pathlib import Path

import generar_edicion as ge


def test_recortar_desc_corta_en_palabra():
    texto = "palabra " * 40
    r = ge.recortar_desc(texto)
    assert len(r) <= ge.DESC_MAX
    assert r.endswith("…")
    assert ge.recortar_desc("corta") == "corta"


def test_descripcion_obra_titulo_largo_entra():
    ev = {"titulo": "Taller de Cultivo de Hongos Comestibles: Técnicas de cultivo a partir de residuos domiciliarios",
          "fecha": "2026-11-12 21:00:00", "lugar": "Teatro Abierto", "url": "https://x"}
    _, desc = ge.titulo_y_descripcion_obra(ev["titulo"], [ev])
    assert len(desc) <= ge.DESC_MAX


def test_descripcion_sala_muchos_shows_entra():
    evs = [{"titulo": f"Un show con un nombre bastante largo número {i}",
            "fecha": f"2026-11-1{i} 21:00:00"} for i in range(5)]
    _, desc = ge.titulo_y_descripcion_venue("Meridiano V", "Av. 71 y 17, La Plata", evs)
    assert len(desc) <= ge.DESC_MAX
    assert desc.startswith("Cartelera de Meridiano V:")


def test_sala_enlaza_otros_shows():
    venue = {"nombre": "Sala X", "slug": "sala-x", "direccion": ""}
    html = ge.render_pagina_venue(venue, [], date(2026, 11, 5),
                                  [{"slug": "show-viejo", "titulo": "Show viejo", "fecha": "2026-10-01"}])
    assert 'href="/en-vivo/obra/show-viejo/"' in html
    assert "Otros shows en esta sala" in html


def test_archivo_enlaza_salas_shows_y_ediciones(tmp_path: Path):
    en_vivo = tmp_path / "en-vivo"
    for rel, h1, extra in (("sala/sala-x", "Sala X", ""),
                           ("obra/show-a", "Show A", ""),
                           ("obra/show-b", "Show B", '<meta name="robots" content="noindex">')):
        d = en_vivo / rel
        d.mkdir(parents=True)
        (d / "index.html").write_text(f"<head>{extra}</head><h1>{h1}</h1>", encoding="utf-8")
    (en_vivo / "2026-11-05").mkdir()
    (en_vivo / "2026-11-05" / "index.html").write_text("x", encoding="utf-8")
    (tmp_path / "cine" / "2026-10-29").mkdir(parents=True)
    (tmp_path / "cine" / "2026-10-29" / "index.html").write_text("x", encoding="utf-8")

    ge.escribir_archivo(en_vivo, date(2026, 11, 5))
    html = (en_vivo / "archivo" / "index.html").read_text(encoding="utf-8")
    for href in ("/en-vivo/sala/sala-x/", "/en-vivo/obra/show-a/",
                 "/en-vivo/2026-11-05/", "/cine/2026-10-29/"):
        assert f'href="{href}"' in html
    assert "/en-vivo/obra/show-b/" not in html  # noindex: no se enlaza


def test_schema_evento_completo():
    import json, re
    ev = {"titulo": "Show X", "fecha": "2026-11-12 21:30:00", "lugar": "Teatro Abierto",
          "categoria": "teatro", "url": "https://entradas.example/x", "imagen": "https://img/x.jpg"}
    data = json.loads(re.search(r">(.*)</script>", ge.render_schema_eventos([ev]), re.S).group(1))
    e = data["itemListElement"][0]["item"]
    assert e["startDate"] == "2026-11-12T21:30:00-03:00"
    assert e["offers"]["url"] == "https://entradas.example/x"
    assert e["url"].startswith("https://movete.info/en-vivo/obra/")
    assert e["organizer"]["name"] and e["description"] and e["image"]
    sin_hora = dict(ev, fecha="2026-11-12 00:00:00")
    data = json.loads(re.search(r">(.*)</script>", ge.render_schema_eventos([sin_hora]), re.S).group(1))
    assert data["itemListElement"][0]["item"]["startDate"] == "2026-11-12"


def test_migas_en_sala_y_obra():
    venue = {"nombre": "Sala X", "slug": "sala-x", "direccion": ""}
    assert '"BreadcrumbList"' in ge.render_pagina_venue(venue, [], date(2026, 11, 5))
    ev = {"titulo": "Show X", "fecha": "2026-11-12 21:30:00", "lugar": "Teatro Abierto", "categoria": "teatro"}
    html = ge.render_pagina_obra("show-x", [ev], date(2026, 11, 5))
    assert '"BreadcrumbList"' in html and '"Show X"' in html
    assert '"BreadcrumbList"' not in ge.render_pagina_obra("show-x", [], date(2026, 11, 5), "Show X")


def test_ficha_enlaza_rubro_hoy_finde_y_portada():
    ev = {"titulo": "Show X", "fecha": "2026-11-12 21:30:00", "lugar": "Teatro Abierto", "categoria": "teatro"}
    html = ge.render_pagina_obra("show-x", [ev], date(2026, 11, 5))
    for href in ('href="/en-vivo/teatro/"', 'href="/en-vivo/hoy/"',
                 'href="/en-vivo/fin-de-semana/"', 'href="/"'):
        assert href in html
    assert "Más teatro en La Plata" in html


def test_ficha_pasada_tambien_enlaza():
    ultima = {"titulo": "Show X", "fecha": "2026-11-01 21:00:00", "sala": "Sala X",
              "sala_slug": "sala-x", "categoria": "musica"}
    html = ge.render_pagina_obra("show-x", [], date(2026, 11, 5), ultima=ultima)
    assert "Más música en vivo en La Plata" in html and 'href="/en-vivo/hoy/"' in html


def test_schema_evento_trae_enddate_del_mismo_dia():
    import json, re
    ev = {"titulo": "Show X", "fecha": "2026-11-12 21:30:00", "lugar": "Teatro Abierto", "categoria": "teatro"}
    data = json.loads(re.search(r">(.*)</script>", ge.render_schema_eventos([ev]), re.S).group(1))
    assert data["itemListElement"][0]["item"]["endDate"] == "2026-11-12"


def test_titulo_sala_nombra_lo_proximo():
    # Dic/2026: "· 4 funciones" tenía CTR de 0,2-0,6 %. Lo que se busca es
    # quién toca, así que el título nombra el próximo show.
    evs = [{"titulo": "ABEL PINTOS presenta Buenaventura Tour", "fecha": "2026-12-12 21:00:00"},
           {"titulo": "Otro show", "fecha": "2026-12-19 21:00:00"}]
    title, desc = ge.titulo_y_descripcion_venue("Hipódromo de La Plata", "", evs)
    assert "Abel Pintos y más" in title
    assert len(title) <= 62
    assert "Próxima: sáb 12/12." in desc


def test_titulo_sala_sin_funciones_no_queda_cortado():
    title, _ = ge.titulo_y_descripcion_venue("Centro Cultural Pasaje Dardo Rocha", "", [])
    assert title == "Centro Cultural Pasaje Dardo Rocha La Plata: cartelera"


def test_titulo_corto_del_show():
    assert ge._titulo_corto("Edita 2026 - Encuentro de editores") == "Edita 2026"
    assert ge._titulo_corto("Frutilla") == "Frutilla"


def test_sala_tiene_preguntas_frecuentes_con_recitales():
    import json, re
    venue = {"nombre": "Hipódromo de La Plata", "slug": "hipodromo-de-la-plata",
             "direccion": "Av. 44 y 115, La Plata", "masivo": True}
    evs = [{"titulo": "Él Mató a un Policía Motorizado", "fecha": "2026-12-19 21:00:00",
            "lugar": "Hipódromo de La Plata", "categoria": "musica"}]
    pagina = ge.render_pagina_venue(venue, evs, ge.date(2026, 12, 17))
    assert "Preguntas frecuentes" in pagina
    assert "¿Quién toca en Hipódromo de La Plata y qué recitales vienen?" in pagina
    assert "Próximos recitales y shows (1)" in pagina
    faq = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', pagina, re.S)
           if '"FAQPage"' in m]
    assert faq and faq[0]["mainEntity"][0]["acceptedAnswer"]["text"].startswith("Las próximas fechas")


def test_sala_sin_funciones_responde_sin_inventar():
    venue = {"nombre": "La Culturosa", "slug": "la-culturosa", "direccion": ""}
    pagina = ge.render_pagina_venue(venue, [], ge.date(2026, 12, 17))
    assert "Por ahora no hay fechas anunciadas" in pagina
    assert "¿Dónde queda" not in pagina
