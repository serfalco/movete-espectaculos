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
        # Lista corta, sin tarjeta: no se lee como un evento repetido.
        self.assertNotIn("event-card", html)
        self.assertIn("antiheroes-lista", html)
        self.assertIn("Cierre del año", html)
        self.assertIn("19:00", html)


if __name__ == "__main__":
    unittest.main()
