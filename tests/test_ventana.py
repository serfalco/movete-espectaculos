"""Las páginas vigentes muestran de hoy a 7 días, como el mapa (13/12/2026)."""
import unittest
from datetime import date

from generar_edicion import aviso_horario, render_html, ventana_vigente, viernes_de_ventana


def ev(titulo, fecha, categoria='teatro'):
    return {'titulo': titulo, 'fecha': f'{fecha} 21:00:00', 'lugar': 'Dynamo Teatro',
            'categoria': categoria, 'fuente': 'genda'}


class VentanaTests(unittest.TestCase):
    def test_domingo_arranca_hoy(self):
        self.assertEqual(ventana_vigente(date(2026, 12, 10), date(2026, 12, 13)), date(2026, 12, 13))

    def test_preedicion_a_futuro_usa_el_jueves(self):
        self.assertEqual(ventana_vigente(date(2026, 12, 17), date(2026, 12, 15)), date(2026, 12, 17))

    def test_viernes_de_la_ventana(self):
        self.assertEqual(viernes_de_ventana(date(2026, 12, 13)), date(2026, 12, 18))
        self.assertEqual(viernes_de_ventana(date(2026, 12, 10)), date(2026, 12, 11))

    def test_vigente_llega_al_sabado_y_la_fechada_al_miercoles(self):
        evs = [ev('Obra del martes', '2026-12-15'), ev('Obra del sabado', '2026-12-19')]
        vigente, _ = render_html(evs, '', hoy=date(2026, 12, 10), desde=date(2026, 12, 13))
        fechada, _ = render_html(evs, '', hoy=date(2026, 12, 10))
        self.assertIn('Obra del sabado', vigente.split('id="lo-que-se-viene"')[0])
        self.assertNotIn('Obra del sabado', fechada.split('id="lo-que-se-viene"')[0])
        self.assertIn('del 13/12 al 19/12', vigente)


class AvisoHorarioTests(unittest.TestCase):
    def test_sin_duda_no_dice_nada(self):
        self.assertEqual(aviso_horario({}), '')

    def test_con_duda(self):
        self.assertIn('otra fuente dice 20:00',
                      aviso_horario({'horario_en_duda': [{'hora': '20:00', 'fuente': 'planilla'}]}))
