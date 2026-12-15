from datetime import date

import generar_edicion as g


def test_directorio_ordena_y_separa():
    salas = [{"slug": "zeta", "nombre": "Zeta Bar", "direccion": "Calle 1, La Plata", "n": 0},
             {"slug": "beta", "nombre": "Beta Teatro", "direccion": "Calle 2 N° 5, La Plata", "n": 3},
             {"slug": "alfa", "nombre": "Alfa", "direccion": "", "n": 1}]
    out = g.render_indice_salas(salas, date(2026, 12, 17))
    assert out.index("/sala/alfa/") < out.index("/sala/beta/") < out.index("Sin funciones")
    assert out.index("Sin funciones") < out.index("/sala/zeta/")
    assert "3 funciones" in out and "1 función" in out
    assert "Calle 2 N° 5</a>" not in out and "Calle 2 N° 5" in out
    assert "noindex" not in out


def test_sitemap_incluye_directorio(tmp_path):
    sala = tmp_path / "en-vivo" / "sala"
    (sala / "x").mkdir(parents=True)
    (sala / "x" / "index.html").write_text("<html></html>")
    (sala / "index.html").write_text("<html></html>")
    g.generar_sitemap(tmp_path / "en-vivo")
    xml = (tmp_path / "sitemap.xml").read_text()
    assert "https://movete.info/en-vivo/sala/</loc>" in xml
