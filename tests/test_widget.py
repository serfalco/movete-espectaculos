import json
from datetime import date
from pathlib import Path

from generar_edicion import datos_widget, escribir_datos_widget


def _ev(titulo, fecha, lugar="Teatro Argentino", cat="teatro", **extra):
    return {"titulo": titulo, "fecha": fecha, "lugar": lugar, "categoria": cat, **extra}


def test_solo_de_hoy_en_adelante_y_sin_cine():
    evs = [_ev("Ayer", "2026-12-14 21:00:00"), _ev("La obra de hoy", "2026-12-15 21:00:00"),
           _ev("Peli", "2026-12-16 20:00:00", cat="cine"), _ev("Mañana", "2026-12-16 20:00:00")]
    d = datos_widget(evs, date(2026, 12, 15))
    assert [e["t"] for e in d["eventos"]] == ["La obra de hoy", "Mañana"]
    e = d["eventos"][0]
    assert e["f"] == "2026-12-15T21:00"
    assert e["u"].startswith("/en-vivo/obra/")
    assert e["c"] == "teatro"


def test_escribe_json(tmp_path: Path):
    n = escribir_datos_widget([_ev("Show", "2026-12-20 21:00:00")], tmp_path, date(2026, 12, 15))
    assert n == 1
    d = json.loads((tmp_path / "widget" / "eventos.json").read_text(encoding="utf-8"))
    assert d["eventos"][0]["t"] == "Show"
    assert isinstance(d["salas"], list)


def test_aviso_en_sala_con_funciones():
    from generar_edicion import bloque_widget_sala
    assert "/insertar/?sala=teatro-argentino" in bloque_widget_sala("teatro-argentino", [{"t": 1}])
    assert bloque_widget_sala("teatro-argentino", []) == ""
