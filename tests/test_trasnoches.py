from datetime import date

import edicion
import generar_edicion as ge
import generar_redes as gr


def _ev(fecha, **k):
    return {"titulo": "Fiesta", "fecha": fecha, "lugar": "Lugar X", "categoria": "musica", **k}


def test_texto_de_la_trasnoche():
    assert edicion.texto_trasnoche("2026-12-25 01:00:00") == "Noche del jueves 24, desde la 1 AM"
    assert edicion.texto_trasnoche("2026-12-25 02:30:00") == "Noche del jueves 24, desde las 2:30 AM"
    assert edicion.texto_trasnoche("2026-12-24 00:00:00") == "Noche del miércoles 23, desde la medianoche"
    assert edicion.dia_de_salida("2027-01-01 02:00:00") == date(2026, 12, 31)
    assert edicion.dia_de_salida("2026-12-24 21:00:00") == date(2026, 12, 24)
    assert not edicion.es_trasnoche("2026-12-24")


def test_tarjeta_dice_la_noche_y_conserva_el_inicio_real():
    html = ge.render_evento(_ev("2026-12-25 01:00:00"))
    assert "Noche del jueves 24, desde la 1 AM" in html and "24 DIC" in html
    assert 'data-dia="2026-12-24"' in html and 'data-franja="noche"' in html
    assert 'data-inicio="2026-12-25T01:00"' in html
    assert '"startDate": "2026-12-25T01:00:00-03:00"' in ge.render_schema_eventos([_ev("2026-12-25 01:00:00")])


def test_funcion_comun_queda_igual():
    html = ge.render_evento(_ev("2026-12-24 21:00:00"))
    assert "21:00 hs" in html and "Noche del" not in html and 'data-dia="2026-12-24"' in html


def test_se_lista_en_el_dia_de_la_noche():
    html, usados = ge._bloques_por_dia([_ev("2026-12-25 01:00:00")], [date(2026, 12, 24)])
    assert len(usados) == 1 and "Jueves 24 de diciembre" in html
    assert edicion.en_esta_semana("2026-12-31 01:00:00", date(2026, 12, 24))
    assert not edicion.en_esta_semana("2026-12-24 01:00:00", date(2026, 12, 24))


def test_ficha_y_redes():
    _, desc = ge.titulo_y_descripcion_obra("Fiesta", [_ev("2026-12-25 01:00:00")])
    assert "noche del jue 24/12, desde la 1 AM" in desc
    assert gr._cuando(_ev("2026-12-25 01:00:00")).endswith("24, desde la 1 AM")


def test_fiestas_la_noche_del_23_no_es_navidad():
    evs = [_ev("2026-12-24 00:00:00", titulo="Incógnita"), _ev("2026-12-25 01:00:00", titulo="Crismas")]
    resumen = ge.bloque_resumen_fiestas(evs, date(2026, 12, 22))
    assert "Crismas" in resumen and "Incógnita" not in resumen
    assert "noche del jue 24/12, desde la 1 AM" in resumen


def test_directorio_de_salas_para_el_buscador():
    d = [{"slug": "teatro-metro", "nombre": "Teatro Metro", "direccion": "Calle 4"}]
    assert ge.datos_widget([], date(2026, 12, 22), d)["directorio"] == d
    assert "data-buscador-mas" in ge.render_buscador(["teatro"])
