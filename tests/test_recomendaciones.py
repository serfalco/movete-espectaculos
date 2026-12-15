from datetime import date

import generar_edicion as g


def ev(t, f, lugar, cat="teatro"):
    return {"titulo": t, "fecha": f, "lugar": lugar, "categoria": cat}


OBRAS = {
    "a": [ev("Obra A", "2026-12-18 21:00:00", "Sala 420")],
    "b": [ev("Obra B", "2026-12-18 20:00:00", "Teatro Abierto", "musica")],
    "c": [ev("Obra C", "2026-12-20 21:00:00", "Sala 420")],
    "d": [ev("Obra D", "2026-12-22 21:00:00", "Espacio 44")],
    "e": [ev("Obra E", "2026-12-23 21:00:00", "Lugar desconocido")],
}


def test_bloques_sin_repetir():
    idx = g.indice_recomendaciones(OBRAS)
    bloques = dict(g.elegir_recomendaciones("a", idx))
    assert [o["slug"] for o in bloques["También el viernes 18/12"]] == ["b"]
    assert [o["slug"] for o in bloques["Más en Sala 420"]] == ["c"]
    vistos = [o["slug"] for lista in bloques.values() for o in lista]
    assert len(vistos) == len(set(vistos)) and "a" not in vistos


def test_cerca_usa_coordenadas_y_cuadras():
    idx = g.indice_recomendaciones(OBRAS)
    bloques = dict(g.elegir_recomendaciones("c", idx))
    cerca = bloques.get("Cerca, a menos de 10 cuadras", [])
    assert all("cuadras" in o["cuando"] for o in cerca)
    assert all(o["slug"] != "e" for o in cerca)  # sin coordenadas no entra


def test_la_ficha_muestra_las_recomendaciones():
    idx = g.indice_recomendaciones(OBRAS)
    html = g.render_pagina_obra("a", OBRAS["a"], date(2026, 12, 17),
                                recomendados=g.render_recomendaciones(g.elegir_recomendaciones("a", idx)))
    assert 'href="/en-vivo/obra/b/"' in html and 'href="/en-vivo/obra/c/"' in html
    assert html.index("obra-reco") < html.index("Más para hacer en La Plata")


def test_sin_otras_obras_no_hay_bloque():
    idx = g.indice_recomendaciones({"a": OBRAS["a"]})
    assert g.render_recomendaciones(g.elegir_recomendaciones("a", idx)) == ""
