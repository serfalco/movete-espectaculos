import re
import unittest

import generar_edicion as g

EV = {"titulo": "Cierre del año", "fecha": "2026-12-17 19:00:00", "lugar": "Pampa Cultural",
      "categoria": "a-plasticas", "url": "https://example.com/x", "fuente": "genda"}


class VidrieraTests(unittest.TestCase):
    def test_tarjeta_normal_es_filtrable(self):
        self.assertIn('data-dia="2026-12-17"', g.render_evento(EV))

    def test_antiheroes_no_duplica_en_el_buscador(self):
        html = g.render_antiheroes([EV])
        self.assertNotIn("data-dia=", html)
        self.assertIn("es-vidriera", html)
        # Agendar y Plan siguen andando: necesitan data-inicio y data-titulo.
        self.assertIn('data-inicio="2026-12-17T19:00"', html)
        self.assertIn('data-titulo="Cierre del año"', html)


if __name__ == "__main__":
    unittest.main()
