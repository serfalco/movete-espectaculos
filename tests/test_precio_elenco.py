"""Precio, disponibilidad y elenco: tarjeta visible y schema.org/Event."""
import json
import re
import unittest
from datetime import date

import generar_edicion as ge


def ev(**k):
    base = {"titulo": "Actúen", "fecha": "2026-11-21 21:00:00", "lugar": "Teatro Abierto",
            "categoria": "teatro", "url": "https://ejemplo.com/entradas", "fuente": "teatrocerca"}
    base.update(k)
    return base


def eventos_ld(html):
    salida = []
    for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        d = json.loads(m)
        # Página de un show: los eventos van sueltos (uno, o una lista).
        salida += [e for e in (d if isinstance(d, list) else [d]) if ge._es_evento_ld(e)]
    return salida


class TextoPrecioTests(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(ge.texto_precio(ev(precio=30000, moneda="ARS")), "$30.000")
        self.assertEqual(ge.texto_precio(ev(precio=0)), "Gratis")
        self.assertEqual(ge.texto_precio(ev(precio=5000, disponibilidad="agotado")), "Agotado")
        self.assertEqual(ge.texto_precio(ev()), "")
        self.assertEqual(ge.texto_precio(ev(precio="30000")), "")


class SchemaTests(unittest.TestCase):
    def test_offers_con_precio_y_disponibilidad(self):
        x = ge.campos_extra_schema(ev(precio=30000, moneda="ARS", disponibilidad="disponible"),
                                   "Teatro Abierto")
        self.assertEqual(x["offers"], {"@type": "Offer", "url": "https://ejemplo.com/entradas",
                                       "price": 30000, "priceCurrency": "ARS",
                                       "availability": "https://schema.org/InStock"})
        self.assertNotIn("isAccessibleForFree", x)

    def test_gratis(self):
        x = ge.campos_extra_schema(ev(precio=0), "Teatro Abierto")
        self.assertEqual(x["offers"]["price"], 0)
        self.assertTrue(x["isAccessibleForFree"])

    def test_sin_datos_no_inventa(self):
        x = ge.campos_extra_schema(ev(), "Teatro Abierto")
        self.assertEqual(x["offers"], {"@type": "Offer", "url": "https://ejemplo.com/entradas"})
        self.assertNotIn("performer", x)

    def test_elenco_solo_en_la_pagina_de_la_obra(self):
        e = ev(elenco=["Letizia Bloisi", "Gerónimo De Urquiza"], precio=30000)
        self.assertNotIn("performer", ge.campos_extra_schema(e, "Teatro Abierto"))
        html = ge.render_pagina_obra("actuen", [e], date(2026, 11, 19))
        (item,) = eventos_ld(html)
        self.assertEqual([p["name"] for p in item["performer"]],
                         ["Letizia Bloisi", "Gerónimo De Urquiza"])
        self.assertIn("Con Letizia Bloisi, Gerónimo De Urquiza", html)
        self.assertIn("$30.000", html)

    def test_tarjeta_de_cartelera_sin_elenco_con_precio(self):
        html = ge.render_evento(ev(elenco=["Letizia Bloisi"], precio=30000))
        self.assertNotIn("Letizia", html)
        self.assertIn("$30.000", html)


if __name__ == "__main__":
    unittest.main()


class SinopsisTests(unittest.TestCase):
    def test_sinopsis_en_la_obra_y_en_su_schema(self):
        s = "Durante años, un escritor mantuvo su prestigio gracias a un pacto sobrenatural."
        html = ge.render_pagina_obra("actuen", [ev(sinopsis=s)], date(2026, 11, 19))
        self.assertIn(f'class="obra-sinopsis"', html)
        (item,) = eventos_ld(html)
        self.assertEqual(item["description"], s)

    def test_cartelera_no_marca_la_sinopsis(self):
        x = ge.campos_extra_schema(ev(sinopsis="Una obra sobre la memoria."), "Teatro Abierto")
        self.assertNotIn("memoria", x["description"])

    def test_sin_sinopsis_va_el_resumen_con_datos(self):
        html = ge.render_pagina_obra("actuen", [ev(precio=5000)], date(2026, 11, 19))
        self.assertNotIn('class="obra-sinopsis"', html)
        self.assertIn('class="obra-resumen"', html)
        self.assertIn("Teatro en La Plata, en Teatro Abierto.", html)
        self.assertIn("Función: sábado 21/11 a las 21:00.", html)
        self.assertIn("Entradas desde $5.000.", html)


class FichaAccionTests(unittest.TestCase):
    def test_boton_segun_el_link(self):
        self.assertEqual(ge.texto_accion(ev()), "Comprar entradas")
        self.assertEqual(ge.texto_accion(ev(fuente="genda")), "Más información")
        self.assertEqual(ge.texto_accion(ev(fuente="genda", url="https://instagram.com/sala")),
                         "Consultar en Instagram")
        self.assertEqual(ge.texto_accion(ev(url="https://wa.me/5492210000000")), "Reservar por WhatsApp")

    def test_ficha_tiene_boton_y_avisar_error(self):
        html = ge.render_pagina_obra("actuen", [ev()], date(2026, 11, 19))
        self.assertIn('>Comprar entradas</a>', html)
        self.assertIn("Avisar un error", html)
        self.assertIn("mailto:", html)
        self.assertIn('href="/sumar/"', html)
        self.assertIn('class="obra-actualizado"', html)

    def test_fecha_de_revision(self):
        pie = ge.link_avisar_error("Actuén", "https://movete.info/x/", date(2026, 12, 16))
        self.assertIn('Datos revisados el <time datetime="2026-12-16">miércoles 16/12/2026</time>', pie)

    def test_huella_ignora_fecha_de_revision(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.html", Path(d) / "b.html"
            for ruta, dia in ((a, 16), (b, 17)):
                pie = ge.link_avisar_error("Actuén", "https://movete.info/x/", date(2026, 12, dia))
                ruta.write_text(f"<main><h1>Actuén</h1>{pie}</main>", encoding="utf-8")
            self.assertEqual(ge._huella(a), ge._huella(b))

    def test_cartelera_sigue_con_el_texto_de_siempre(self):
        self.assertIn("Entradas y más info", ge.render_evento({**ev(), "fuente": "livepass"}))


class GratisYGorraTests(unittest.TestCase):
    def test_texto_de_la_tarjeta(self):
        self.assertEqual(ge.texto_precio(ev(titulo="Show a la gorra")), "A la gorra")
        self.assertEqual(ge.texto_precio(ev(sinopsis="Entrada libre y gratuita")), "Gratis")
        self.assertEqual(ge.texto_precio(ev(precio_texto="Gratis")), "Gratis")
        self.assertEqual(ge.texto_precio(ev()), "")

    def test_nunca_asume_gratis(self):
        self.assertEqual(ge.tipo_precio(ev()), "")
        self.assertEqual(ge.tipo_precio(ev(precio=5000)), "pago")
        self.assertEqual(ge.tipo_precio(ev(titulo="Gratitud")), "")

    def test_tarjeta_lleva_data_precio(self):
        html = ge.render_evento(ev(titulo="Impro a la gorra"))
        self.assertIn('data-precio="gorra"', html)
        self.assertIn("A la gorra", html)

    def test_ficha_de_obra_dice_precio_no_informado(self):
        self.assertIn("Precio no informado", ge.render_evento(ev(), link_obra=False))
        self.assertNotIn("Precio no informado", ge.render_evento(ev()))

    def test_filtro_solo_si_hay_alguno(self):
        self.assertIn("Gratis y a la gorra", ge.render_buscador(["teatro"], True))
        self.assertNotIn("Gratis y a la gorra", ge.render_buscador(["teatro"], False))
