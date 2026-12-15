from datetime import date

import generar_edicion as g

HOY = date(2026, 12, 16)
EVS = [
    {"titulo": "Recital a la gorra", "fecha": "2026-12-19 21:00:00", "lugar": "Sala 420", "categoria": "musica"},
    {"titulo": "Obra paga", "fecha": "2026-12-20 21:00:00", "lugar": "Sala 420", "categoria": "teatro", "precio": 8000},
    {"titulo": "Teatro en City Bell", "fecha": "2026-12-21 20:00:00",
     "lugar": "Teatro de Cámara de City Bell", "categoria": "teatro"},
]


def test_gratis_solo_lo_que_dice_gratis():
    out = g.render_pagina_agenda("gratis", EVS, HOY)
    assert "Recital a la gorra" in out and "Obra paga" not in out and "Teatro en City Bell" not in out
    assert "noindex" not in out


def test_gratis_vacia_no_se_indexa():
    assert "noindex" in g.render_pagina_agenda("gratis", EVS[1:], HOY)


def test_city_bell_filtra_por_zona():
    out = g.render_pagina_agenda("city-bell", EVS, HOY)
    assert "Teatro en City Bell" in out and "Recital a la gorra" not in out


def test_se_escriben_las_paginas(tmp_path):
    g.escribir_paginas_agenda(EVS, tmp_path, HOY)
    assert (tmp_path / "gratis" / "index.html").exists()
    assert (tmp_path / "city-bell" / "index.html").exists()
