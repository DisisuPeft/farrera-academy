"""Reporte de áreas de mejora (dic 2026): R07 (segunda imagen en la tarjeta),
R08 (alineación centrada/justificada) y R11 (texto en el bloque con video)."""
import base64

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from capacitacion.models import ContenidoBloque, ContenidoBloqueItem
from capacitacion.serializers.curso import MENSAJE_PIE_REVERSO_FALTANTE
from common.sanitizar_html import sanitizar_texto_enriquecido
from .base import CapacitacionTestBase

_PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
)


def _png(nombre='reverso.png'):
    return SimpleUploadedFile(nombre, _PNG_1X1, content_type='image/png')


class R07SegundaImagenDeTarjetaTests(CapacitacionTestBase):
    """R07: una tarjeta admite una segunda imagen (reverso) para voltearse."""

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_texto, orden=1)
        self.item = ContenidoBloqueItem.objects.create(
            bloque=self.bloque, orden=1, titulo='Misión',
            imagen_url='https://ejemplo.test/frente.png', imagen_descripcion='Frente',
        )
        self.url = f'/api/capacitacion/bloque-items/{self.item.id}/'

    def test_segunda_imagen_por_enlace_con_pie_se_guarda(self):
        resp = self.client.patch(self.url, {
            'imagen_reverso_url': 'https://ejemplo.test/reverso.png',
            'imagen_reverso_descripcion': ' Equipo en planta ', 'imagen_reverso_fecha': '2024',
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['imagen_reverso_url'], 'https://ejemplo.test/reverso.png')
        self.assertEqual(resp.data['imagen_reverso_descripcion'], 'Equipo en planta')
        self.assertEqual(resp.data['imagen_reverso_fecha'], '2024')
        # la primera imagen no cambia
        self.assertEqual(resp.data['imagen_url'], 'https://ejemplo.test/frente.png')

    def test_segunda_imagen_sin_pie_se_rechaza(self):
        resp = self.client.patch(self.url, {'imagen_reverso_url': 'https://ejemplo.test/r.png'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['imagen_reverso_descripcion'], [MENSAJE_PIE_REVERSO_FALTANTE])

    def test_segunda_imagen_subida_como_archivo_usa_url_protegida(self):
        resp = self.client.patch(self.url, {
            'imagen_reverso_archivo': _png(), 'imagen_reverso_descripcion': 'Reverso',
        }, format='multipart')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['imagen_reverso_archivo'].startswith('/api/media/capacitacion/imagenes/items/'))

    def test_el_pie_del_reverso_no_admite_html(self):
        resp = self.client.patch(self.url, {
            'imagen_reverso_url': 'https://ejemplo.test/r.png',
            'imagen_reverso_descripcion': '<b>Equipo</b><script>x()</script>',
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['imagen_reverso_descripcion'], 'Equipox()')

    def test_tarjeta_sin_segunda_imagen_sigue_igual(self):
        resp = self.client.patch(self.url, {'titulo': 'Visión'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['imagen_reverso_url'], '')
        self.assertIsNone(resp.data['imagen_reverso_archivo'])

    def test_el_colaborador_recibe_la_segunda_imagen_y_su_pie(self):
        self.item.imagen_reverso_url = 'https://ejemplo.test/r.png'
        self.item.imagen_reverso_descripcion = 'Reverso'
        self.item.imagen_reverso_fuente = 'Archivo GF'
        self.item.save()
        client = APIClient()
        client.force_authenticate(self.colaborador)
        resp = client.get(f'/api/capacitacion/ver/bloques/?tema={self.tema_a.id}')
        self.assertEqual(resp.status_code, 200)
        item = next(b for b in resp.data['results'] if b['id'] == self.bloque.id)['bloque_items'][0]
        self.assertEqual(
            (item['imagen_reverso_url'], item['imagen_reverso_descripcion'], item['imagen_reverso_fuente']),
            ('https://ejemplo.test/r.png', 'Reverso', 'Archivo GF'),
        )


class R08AlineacionSanitizadorTests(SimpleTestCase):
    """R08: el editor guarda la alineación como clase del <p>; el backend solo
    acepta las dos clases de alineación, nunca una clase libre."""

    def test_conserva_parrafo_centrado_y_justificado(self):
        html = '<p class="text-center">Centro</p><p class="text-justify">Justificado</p>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_descarta_cualquier_otra_clase(self):
        self.assertEqual(sanitizar_texto_enriquecido('<p class="fixed inset-0">x</p>'), '<p>x</p>')
        self.assertEqual(sanitizar_texto_enriquecido('<p class="text-center fixed">x</p>'), '<p>x</p>')

    def test_la_clase_solo_se_acepta_en_parrafos(self):
        self.assertEqual(sanitizar_texto_enriquecido('<li class="text-center">x</li>'), '<li>x</li>')


class R08AlineacionEnBloqueTests(CapacitacionTestBase):
    def test_bloque_guarda_y_devuelve_el_parrafo_centrado(self):
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1,
            'texto': '<p class="text-center">Bienvenida</p><p class="text-justify" style="color:red">Cuerpo</p>',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['texto'], '<p class="text-center">Bienvenida</p><p class="text-justify">Cuerpo</p>')


class R11TextoConVideoTests(CapacitacionTestBase):
    """R11: el bloque con video guarda su texto enriquecido junto al video."""

    def test_texto_con_formato_y_video_se_guardan_juntos(self):
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1,
            'video_url': 'https://www.youtube.com/watch?v=abc',
            'texto': '<p class="text-center"><strong>Mira</strong> el video</p>',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['texto'], '<p class="text-center"><strong>Mira</strong> el video</p>')
        self.assertEqual(resp.data['video_url'], 'https://www.youtube.com/watch?v=abc')
