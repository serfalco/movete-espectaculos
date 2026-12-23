import unittest
from datetime import date

from generar_edicion import render_evento, render_html
from venues import venue_info, venue_slug, venue_canonico



# Una sala con dirección y sin coordenadas, para probar que no se inventan.
from unittest import mock as _mock
from venues import VENUES_DIRECCIONES as _VD
SALA_SIN_COORDENADAS = _mock.patch.dict(
    _VD, {'_sala_de_prueba': ('Sala de Prueba', 'Calle 7 N° 1, La Plata', ['sala de prueba'])})

class VenueInfoTests(unittest.TestCase):
    def test_aliases_comparten_direccion(self):
        esperado = "Av. 44 N° 496 entre 4 y 5, La Plata"
        self.assertEqual(venue_info("ESPACIO 44")["direccion"], esperado)
        self.assertEqual(venue_info("Teatro Espacio 44")["direccion"], esperado)

    def test_coliseo_con_nombre_extendido(self):
        info = venue_info("Teatro y Museo Coliseo Podestá")
        self.assertEqual(info["nombre"], "Teatro Coliseo Podestá")
        self.assertIn("Calle 10", info["direccion"])

    def test_evento_con_direccion_muestra_como_llegar(self):
        html = render_evento({
            "titulo": "Primera noche",
            "fecha": "2026-06-28 19:00:00",
            "lugar": "LA MERCERIA TEATRO",
            "categoria": "teatro",
        })
        self.assertIn("Cómo llegar", html)
        self.assertIn("google.com/maps/search", html)
        self.assertIn("Calle+1+N%C2%B0+210", html)

    def test_evento_sin_direccion_no_inventa_mapa(self):
        html = render_evento({
            "titulo": "Evento de prueba",
            "fecha": "2026-06-28 19:00:00",
            "lugar": "Lugar todavía sin verificar",
            "categoria": "teatro",
        })
        self.assertNotIn("Cómo llegar", html)

    def test_categoria_queda_junto_a_la_fecha(self):
        html = render_evento({
            "titulo": "Una obra",
            "fecha": "2026-06-28 19:00:00",
            "lugar": "Espacio 44",
            "categoria": "teatro",
        })
        bloque_superior = html.split("</div>", 1)[0]
        self.assertIn("event-date", bloque_superior)
        self.assertIn("Teatro", bloque_superior)

    def test_sociedad_platense_de_stand_up_tiene_direccion(self):
        info = venue_info("Sociedad Platense de Stand Up")
        self.assertEqual(info["nombre"], "Sociedad Platense de Stand Up")
        self.assertEqual(
            info["direccion"],
            "Calle 43 N° 1349 esquina 22, La Plata",
        )

    def test_tres_empanadas_abre_la_cartelera_de_stand_up(self):
        # El segundo evento es el mismo show fijo que una fuente publica el
        # mismo viernes (26/6): no debe generar una segunda tarjeta.
        html, info = render_html(
            [
                {
                    "titulo": "Otra fecha de humor",
                    "fecha": "2026-06-25 20:00:00",
                    "lugar": "Espacio 44",
                    "categoria": "stand-up",
                },
                {
                    "titulo": "Sociedad Platense de Stand Up",
                    "fecha": "2026-06-26 21:30:00",
                    "lugar": "Tres Empanadas Comedia",
                    "categoria": "stand-up",
                },
            ],
            generado="2026-06-25T10:00:00",
            hoy=date(2026, 6, 28),
            categoria="stand-up",
        )
        cartelera = html.split('<section id="esta-semana"', 1)[1].split(
            '<section id="lo-que-se-viene"', 1
        )[0]

        self.assertEqual(info["esta_semana"], 2)
        # El show fijo aparece una sola vez pese al duplicado de la fuente,
        # y abre la cartelera (destacado, viernes) antes del evento del jueves.
        self.assertEqual(cartelera.count(">Sociedad Platense de Stand Up<"), 1)
        self.assertLess(
            cartelera.index("Viernes 26 de junio"),
            cartelera.index("Jueves 25 de junio"),
        )
        self.assertIn("21:30 hs", cartelera)
        # El nombre de la sala ahora linkea a su pagina propia.
        self.assertIn("/en-vivo/sala/tres-empanadas-comedia/", cartelera)
        self.assertIn("Calle+43+N%C2%B0+1349+esquina+22%2C+La+Plata", cartelera)


class VenueCanonicoTests(unittest.TestCase):
    def test_slug_seo_friendly(self):
        self.assertEqual(venue_slug("Teatro Coliseo Podestá"), "teatro-coliseo-podesta")
        self.assertEqual(venue_slug("Tres Empanadas Comedia"), "tres-empanadas-comedia")

    def test_sala_con_direccion_tiene_pagina(self):
        info = venue_canonico("Tres Empanadas Comedia")
        self.assertIsNotNone(info)
        self.assertEqual(info["slug"], "tres-empanadas-comedia")
        self.assertFalse(info["masivo"])
        self.assertIn("Calle 43", info["direccion"])

    def test_masivo_tiene_pagina_y_direccion(self):
        info = venue_canonico("Estadio Único Diego Maradona")
        self.assertIsNotNone(info)
        self.assertTrue(info["masivo"])
        self.assertEqual(info["direccion"], "Av. 25 y Av. 32, La Plata")
        self.assertEqual(info["slug"], "estadio-unico-diego-maradona")

    def test_sala_confirmada_trae_coordenadas(self):
        info = venue_canonico("Tres Empanadas Comedia")
        self.assertAlmostEqual(info["lat"], -34.923728)
        self.assertAlmostEqual(info["lng"], -57.971826)

    def test_masivo_con_coordenadas_confirmadas_las_trae(self):
        info = venue_canonico("Teatro Argentino de La Plata")
        self.assertTrue(info["masivo"])
        self.assertIsNotNone(info["lat"])
        self.assertIsNone(venue_canonico("Estadio Único Diego Maradona")["lat"])

    @SALA_SIN_COORDENADAS
    def test_sala_sin_coordenadas_no_las_inventa(self):
        # Desde el 14/12/2026 todas las salas reales tienen coordenadas: se
        # prueba con una sala de mentira que solo tiene dirección.
        info = venue_info("Sala de Prueba")
        self.assertTrue(info["direccion"])
        self.assertIsNone(info["lat"])
        self.assertIsNone(info["lng"])
        self.assertIsNone(venue_info("Lugar todavía sin verificar")["lat"])

    def test_coordenadas_dentro_de_gran_la_plata(self):
        from venues import VENUES_DIRECCIONES
        for clave, (_n, _d, _a, *resto) in VENUES_DIRECCIONES.items():
            if resto:
                lat, lng = resto[0]
                self.assertTrue(-35.05 < lat < -34.78, clave)
                self.assertTrue(-58.20 < lng < -57.80, clave)

    def test_lugar_generico_no_tiene_pagina(self):
        self.assertIsNone(venue_canonico("La Plata"))
        self.assertIsNone(venue_canonico("Lugar todavía sin verificar"))


if __name__ == "__main__":
    unittest.main()


def test_imagen_por_defecto_de_sala_solo_si_falta():
    from generar_edicion import completar_imagen_de_sala
    eventos = [
        {"lugar": "Tres Empanadas Comedia", "imagen": ""},
        {"lugar": "Tres Empanadas", "imagen": "https://fuente/afiche.jpg"},
        {"lugar": "Sociedad Platense de Stand Up"},
        {"lugar": "Un lugar cualquiera"},
    ]
    assert completar_imagen_de_sala(eventos) == 2
    assert eventos[0]["imagen"].endswith("/salas/tres-empanadas-comedia.webp")
    assert eventos[1]["imagen"] == "https://fuente/afiche.jpg"
    assert eventos[2]["imagen"].endswith("/salas/tres-empanadas-comedia.webp")
    assert not eventos[3].get("imagen")


def test_sala_tiene_parrafo_fijo_y_enlaces():
    from datetime import date
    import generar_edicion as ge
    venue = {"nombre": "Sala X", "slug": "sala-x", "direccion": "Calle 1 N° 2, La Plata"}
    evs = [{"titulo": "Show A", "fecha": "2026-11-20 21:00:00", "lugar": "Sala X", "categoria": "musica"}]
    ant = [{"slug": "b", "titulo": "Show B", "fecha": "2026-09-05", "categoria": "musica"},
           {"slug": "c", "titulo": "Show C", "fecha": "2026-10-01", "categoria": "stand-up"}]
    html = ge.render_pagina_venue(venue, evs, date(2026, 11, 19), ant)
    assert "Sala X queda en Calle 1 N° 2, La Plata." in html
    assert "3 shows ahí desde septiembre de 2026" in html
    assert "sobre todo de música" in html
    assert 'href="/en-vivo/musica/"' in html and 'href="/en-vivo/hoy/"' in html


def test_sala_sin_historia_no_inventa_texto():
    from datetime import date
    import generar_edicion as ge
    venue = {"nombre": "Sala Y", "slug": "sala-y", "direccion": ""}
    html = ge.render_pagina_venue(venue, [], date(2026, 11, 19), [])
    assert "llevamos registrados" not in html


def _json_ld(html):
    import json
    import re
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


def test_evento_en_sala_confirmada_lleva_geo():
    import generar_edicion as ge
    ev = {"titulo": "Show", "fecha": "2026-11-20 21:30:00", "lugar": "Tres Empanadas Comedia",
          "categoria": "stand-up"}
    data = _json_ld(ge.render_schema_eventos([ev]))[0]
    lugar = data["itemListElement"][0]["item"]["location"]
    assert lugar["geo"] == {"@type": "GeoCoordinates", "latitude": -34.923728, "longitude": -57.971826}


@SALA_SIN_COORDENADAS
def test_evento_sin_coordenadas_no_lleva_geo():
    import generar_edicion as ge
    for lugar in ("Sala de Prueba", "Lugar todavía sin verificar"):
        ev = {"titulo": "Show", "fecha": "2026-11-20 21:30:00", "lugar": lugar, "categoria": "teatro"}
        data = _json_ld(ge.render_schema_eventos([ev]))[0]
        assert "geo" not in data["itemListElement"][0]["item"]["location"]


@SALA_SIN_COORDENADAS
def test_pagina_de_sala_lleva_geo_solo_si_lo_tiene():
    from datetime import date
    import generar_edicion as ge
    con = ge.render_pagina_venue(venue_canonico("Casa Hereje"), [], date(2026, 11, 19), [])
    place = next(d for d in _json_ld(con) if d.get("@type") == "Place")
    assert place["geo"]["latitude"] == -34.914294
    sin = ge.render_pagina_venue(venue_canonico("Sala de Prueba"), [], date(2026, 11, 19), [])
    place = next(d for d in _json_ld(sin) if d.get("@type") == "Place")
    assert "geo" not in place


def test_todas_las_masivas_tienen_direccion():
    from venues import VENUES_MASIVOS
    for nombre, _ in VENUES_MASIVOS.values():
        assert venue_canonico(nombre)["direccion"], nombre
    assert venue_canonico("Estadio UNO")["direccion"] != venue_canonico("Estadio Único")["direccion"]


def test_dias_habituales_solo_con_mayoria_clara():
    import generar_edicion as ge
    viernes = [f"2026-10-{d:02d}" for d in (2, 9, 16, 23, 30)]
    sabados = [f"2026-10-{d:02d}" for d in (3, 10, 17, 24)]
    assert ge.dias_habituales(viernes + sabados) == "viernes y sábados"
    assert ge.dias_habituales(viernes) == ""
    assert ge.dias_habituales([f"2026-10-{d:02d}" for d in range(1, 15)]) == ""


def test_sala_sobre_cerca_y_cerrada():
    from datetime import date
    import generar_edicion as ge
    hoy = date(2026, 12, 23)
    salas = [venue_canonico(n) for n in ("Teatro Argentino", "Teatro Metro", "Casa Unclan", "Teatro Coliseo Podestá")]
    html = ge.render_pagina_venue(salas[0], [], hoy, [], salas)
    assert "Alberto Ginastera" in html and "queda en Av. 51 entre 9 y 10" in html
    cerca = html.split("Otras salas cerca")[1].split("</ul>")[0]
    assert "/en-vivo/sala/teatro-coliseo-podesta/" in cerca
    assert "teatro-argentino" not in cerca and "casa-unclan" not in cerca
    cerrada = ge.render_pagina_venue(salas[2], [], hoy, [], salas)
    assert "cerró el 20 de diciembre de 2026" in cerrada
    assert "semana que viene" not in cerrada and "FAQPage" not in cerrada


def test_descripciones_corresponden_a_salas_del_catalogo():
    from venues import VENUES_SOBRE, VENUES_CERRADAS, VENUES_DIRECCIONES, VENUES_MASIVOS
    slugs = {(venue_canonico(n) or {}).get("slug")
             for n, *_ in list(VENUES_MASIVOS.values()) + list(VENUES_DIRECCIONES.values())}
    assert set(VENUES_SOBRE) | set(VENUES_CERRADAS) <= slugs
