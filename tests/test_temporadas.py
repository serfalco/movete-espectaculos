from datetime import date

import generar_edicion as ge


def test_carnaval_2027_cae_en_febrero():
    assert ge.rango_temporada("carnaval", date(2026, 11, 18)) == (date(2027, 2, 6), date(2027, 2, 9))


def test_temporada_en_curso_y_proxima():
    assert ge.rango_temporada("verano", date(2027, 1, 10)) == (date(2026, 12, 20), date(2027, 2, 28))
    assert ge.rango_temporada("aniversario-de-la-plata", date(2026, 11, 30))[0] == date(2027, 11, 14)


def test_pagina_temporada_con_y_sin_funciones():
    evs = [{"titulo": f"Obra {i}", "fecha": f"2026-12-2{i} 21:00:00", "lugar": "Teatro Abierto",
            "categoria": "teatro"} for i in range(1, 5)]
    html = ge.render_pagina_temporada("verano", evs, date(2026, 12, 18))
    assert "Qué hacer en el verano en La Plata" in html and "noindex" not in html
    assert "Obra 1" in html
    vacia = ge.render_pagina_temporada("verano", [], date(2026, 12, 18))
    assert "noindex" in vacia and "Todavía no hay funciones" in vacia


def test_fiestas_responde_arriba_donde_cenar_y_donde_salir():
    def ev(titulo, fecha, **k):
        return {"titulo": titulo, "fecha": fecha, "lugar": "Lugar X", "categoria": "musica", **k}
    evs = [
        ev("Cena de Navidad", "2026-12-24 21:00:00", precio=110000),
        ev("Fiesta Uno", "2026-12-24 23:59:00"),
        ev("Fiesta Dos", "2026-12-25 02:00:00"),
        ev("Brindis", "2026-12-31 23:55:00"),
        ev("Feria", "2026-12-22 17:00:00"),
    ]
    html = ge.render_pagina_temporada("fiestas", evs, date(2026, 12, 22))
    assert "Año Nuevo 2027 en La Plata" in html
    cenas, resto = html.split("Dónde cenar en Nochebuena")[1].split("Fiestas y salidas de Navidad")
    navidad, anio = resto.split("Fiestas de Año Nuevo 2027")
    assert "Cena de Navidad" in cenas and "Fiesta Uno" not in cenas
    assert "Fiesta Uno" in navidad and "Fiesta Dos" in navidad
    assert "Brindis" in anio.split("</section>")[0]
    assert "Feria" not in navidad and "madrugada" not in navidad
    # Pasada la Navidad, no queda en la respuesta.
    despues = ge.render_pagina_temporada("fiestas", evs, date(2026, 12, 27))
    assert "Dónde cenar" not in despues and "Fiestas de Año Nuevo 2027" in despues


def test_ficha_de_navidad_enlaza_a_las_fiestas():
    assert "/en-vivo/fiestas/" in ge.enlace_fiestas([{"fecha": "2026-12-24 21:00:00"}])
    assert ge.enlace_fiestas([{"fecha": "2026-12-22 21:00:00"}]) == ""


def test_direccion_sin_ciudad_repetida():
    html = ge.render_evento({"titulo": "Obra", "fecha": "2026-12-22 21:00:00", "lugar": "Lugar X",
                             "direccion": "Calle 6 N° 572, La Plata, La Plata", "categoria": "teatro"})
    assert "La Plata, La Plata" not in html


def test_carnaval_sin_cronograma_muestra_el_ultimo_como_referencia(monkeypatch):
    monkeypatch.setattr(ge, "CORSOS", {2026: ge.CORSOS[2026]})
    html = ge.render_pagina_temporada("carnaval", [], date(2026, 12, 23))
    assert "noindex" not in html
    assert "Carnaval 2027 en La Plata: corsos" in html
    assert "lunes 8 de febrero y el martes 9 de febrero" in html
    assert "Todavía no tenemos el cronograma de corsos de 2027" in html
    assert "Así fueron los corsos de 2026 (fechas ya pasadas)" in html
    assert '"FAQPage"' in html


def test_carnaval_con_cronograma_del_anio(monkeypatch):
    monkeypatch.setattr(ge, "CORSOS", {2026: ge.CORSOS[2026], 2027: {
        "fuentes": [("Fuente", "https://example.com/")],
        "festejos": [("Corso Uno", "1 y 2", "Tolosa", [("2027-02-05", "18:00")]),
                     ("Corso Dos", "3 y 4", "Gorina", [("2027-02-20", "18:00")])]}})
    html = ge.render_pagina_temporada("carnaval", [], date(2027, 2, 12))
    # Pasó el feriado pero queda un corso: sigue siendo la página de 2027.
    assert "Cronograma de corsos 2027" in html and "Corso Dos" in html
    assert "Corso Uno" not in html and "de 2026" not in html
    assert ge.rango_temporada("carnaval", date(2027, 2, 21))[0].year == 2028


def test_semana_santa_2027_pega_con_el_24_de_marzo():
    assert ge.rango_temporada("semana-santa", date(2026, 12, 23)) == (date(2027, 3, 24), date(2027, 3, 28))
    assert ge._inicio_semana_santa(2026) == date(2026, 4, 2)


def test_semana_santa_sin_horarios_del_anio(monkeypatch):
    monkeypatch.setattr(ge, "CELEBRACIONES", {2026: ge.CELEBRACIONES[2026]})
    html = ge.render_pagina_temporada("semana-santa", [], date(2026, 12, 23))
    assert "noindex" not in html
    assert "Viernes Santo es el 26 de marzo (feriado)" in html
    assert "miércoles 24 de marzo es feriado por el Día de la Memoria" in html
    assert "Todavía no tenemos los horarios de 2027" in html
    assert "Así fue en la Catedral en 2026 (fechas ya pasadas)" in html
    assert "/en-vivo/carnaval/" in html


def test_semana_santa_con_horarios_del_anio(monkeypatch):
    monkeypatch.setattr(ge, "CELEBRACIONES", {2027: {
        "fuentes": [("F", "https://example.com/")],
        "items": [("2027-03-25", "Jueves Santo", "misa"), ("2027-03-26", "Viernes Santo", "Vía Crucis")]}})
    html = ge.render_pagina_temporada("semana-santa", [], date(2027, 3, 26))
    assert "Celebraciones en la Catedral, 2027" in html and "ya pasadas" not in html
    assert "<strong>Jueves Santo</strong>" not in html and "<strong>Viernes Santo</strong>" in html
