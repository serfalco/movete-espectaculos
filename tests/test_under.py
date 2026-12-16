from datetime import date

import generar_edicion as g

HOY = date(2026, 12, 16)


def ev(titulo, lugar, cat="teatro", fuente="alternativa", fecha="2026-12-19 21:00:00"):
    return {"titulo": titulo, "fecha": fecha, "lugar": lugar, "categoria": cat, "fuente": fuente}


def test_salas_independientes_son_under():
    for lugar in ("Escenario 40", "Ciudad de Gatos", "Dynamo Teatro", "Sala 420",
                  "Tres Empanadas Comedia", "Teatro de Cámara de City Bell"):
        assert g.es_under(ev("x", lugar)), lugar


def test_oficiales_masivos_y_ticketeras_no():
    for lugar in ("Teatro Argentino - Centro Provincial de las Artes", "TEATRO MUNICIPAL COLISEO PODESTÁ",
                  "Teatro Ópera La Plata", "Hipódromo de La Plata", "Plaza Moreno", "Parque Cívico",
                  "Estadio UNO Jorge Luis Hirschi - Estudiantes de la Plata", "Brandsen Cine Teatro Munic",
                  "Teatro de la UNLP", "Espacio Live La Plata", "La Plata", ""):
        assert not g.es_under(ev("x", lugar)), lugar
    assert not g.es_under(ev("x", "Espacio Live La Plata", fuente="livepass"))
    assert not g.es_under(ev("x", "Sala 420", cat="charlas"))


def test_tarjeta_widget_y_pagina():
    under, grande = ev("Obra chica", "Sala 420"), ev("Ópera grande", "Teatro Argentino La Plata")
    assert 'data-under="1"' in g.render_evento(under)
    assert 'data-under' not in g.render_evento(grande)
    w = {e["t"]: e["n"] for e in g.datos_widget([under, grande], HOY)["eventos"]}
    assert w == {"Obra chica": 1, "Ópera grande": 0}
    out = g.render_pagina_agenda("under", [under, grande], HOY)
    assert "Obra chica" in out and "Ópera grande" not in out and "noindex" not in out


def test_se_escribe_la_pagina(tmp_path):
    g.escribir_paginas_agenda([ev("Obra chica", "Sala 420")], tmp_path, HOY)
    assert (tmp_path / "under" / "index.html").exists()


def test_buscador_tiene_filtro_under_solo_si_hay():
    assert 'data-grupo="under"' in g.render_buscador(["teatro"], hay_under=True)
    assert 'data-grupo="under"' not in g.render_buscador(["teatro"])
