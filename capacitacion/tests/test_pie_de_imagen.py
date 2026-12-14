import base64

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from capacitacion.models import ContenidoBloque, ContenidoBloqueItem
from capacitacion.serializers.curso import MENSAJE_PIE_FALTANTE
from .base import CapacitacionTestBase

_PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
)


def _png():
    return SimpleUploadedFile('foto.png', _PNG_1X1, content_type='image/png')


class PieDeImagenBloqueTests(CapacitacionTestBase):
    """Toda imagen de contenido debe llevar pie de imagen (descripción
    obligatoria; fuente y fecha opcionales)."""

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)

    def _crear(self, **extra):
        payload = {'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1, **extra}
        return self.client.post('/api/capacitacion/bloques/', payload, format='json')

    def test_imagen_por_enlace_sin_descripcion_se_rechaza(self):
        resp = self._crear(imagen_url='https://ejemplo.test/a.png')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['imagen_descripcion'], [MENSAJE_PIE_FALTANTE])

    def test_descripcion_de_solo_espacios_no_cuenta(self):
        resp = self._crear(imagen_url='https://ejemplo.test/a.png', imagen_descripcion='   ')
        self.assertEqual(resp.status_code, 400)

    def test_imagen_con_pie_completo_se_guarda_y_se_devuelve(self):
        resp = self._crear(
            imagen_url='https://ejemplo.test/a.png',
            imagen_descripcion='  Planta de Tuxtla  ', imagen_fuente='Archivo GF', imagen_fecha='marzo 2025',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['imagen_descripcion'], 'Planta de Tuxtla')
        self.assertEqual(resp.data['imagen_fuente'], 'Archivo GF')
        self.assertEqual(resp.data['imagen_fecha'], 'marzo 2025')

    def test_fuente_y_fecha_son_opcionales(self):
        resp = self._crear(imagen_url='https://ejemplo.test/a.png', imagen_descripcion='Planta')
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_archivo_subido_sin_descripcion_se_rechaza(self):
        resp = self.client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1, 'imagen_archivo': _png(),
        }, format='multipart')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('imagen_descripcion', resp.data)

    def test_archivo_subido_con_descripcion_se_acepta(self):
        resp = self.client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1, 'imagen_archivo': _png(),
            'imagen_descripcion': 'Foto del equipo',
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_bloque_sin_imagen_no_necesita_pie(self):
        self.assertEqual(self._crear(texto='solo texto').status_code, 201)

    def test_patch_de_texto_en_bloque_con_imagen_sin_pie_se_rechaza(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1, imagen_url='https://ejemplo.test/a.png',
        )
        resp = self.client.patch(f'/api/capacitacion/bloques/{bloque.id}/', {'texto': 'nuevo'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_patch_que_agrega_el_pie_se_acepta(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1, imagen_url='https://ejemplo.test/a.png',
        )
        resp = self.client.patch(
            f'/api/capacitacion/bloques/{bloque.id}/', {'imagen_descripcion': 'Agregada'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_patch_que_borra_la_descripcion_de_una_imagen_se_rechaza(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1,
            imagen_url='https://ejemplo.test/a.png', imagen_descripcion='Original',
        )
        resp = self.client.patch(f'/api/capacitacion/bloques/{bloque.id}/', {'imagen_descripcion': ''}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_quitar_la_imagen_permite_quitar_el_pie(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1,
            imagen_url='https://ejemplo.test/a.png', imagen_descripcion='Original',
        )
        resp = self.client.patch(
            f'/api/capacitacion/bloques/{bloque.id}/', {'imagen_url': '', 'imagen_descripcion': ''}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_el_pie_no_admite_html(self):
        resp = self._crear(imagen_url='https://ejemplo.test/a.png', imagen_descripcion='<b>Planta</b><script>x</script>')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertNotIn('<', resp.data['imagen_descripcion'])


class PieDeImagenItemTests(CapacitacionTestBase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_texto, orden=1)

    def test_item_con_imagen_sin_descripcion_se_rechaza(self):
        resp = self.client.post('/api/capacitacion/bloque-items/', {
            'bloque': self.bloque.id, 'orden': 1, 'imagen_url': 'https://ejemplo.test/t.png',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('imagen_descripcion', resp.data)

    def test_item_vacio_recien_agregado_no_necesita_pie(self):
        resp = self.client.post('/api/capacitacion/bloque-items/', {
            'bloque': self.bloque.id, 'orden': 1, 'titulo': '', 'imagen_url': '',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_item_con_archivo_y_pie_se_acepta(self):
        item = ContenidoBloqueItem.objects.create(bloque=self.bloque, orden=1)
        resp = self.client.patch(f'/api/capacitacion/bloque-items/{item.id}/', {
            'imagen_archivo': _png(), 'imagen_descripcion': 'Tarjeta', 'imagen_fecha': '2024',
        }, format='multipart')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['imagen_fecha'], '2024')


class PieDeImagenColaboradorTests(CapacitacionTestBase):
    def test_el_colaborador_recibe_el_pie_del_bloque_y_de_sus_items(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1, imagen_url='https://ejemplo.test/a.png',
            imagen_descripcion='Planta', imagen_fuente='Archivo GF', imagen_fecha='2025',
        )
        ContenidoBloqueItem.objects.create(
            bloque=bloque, orden=1, imagen_url='https://ejemplo.test/t.png', imagen_descripcion='Tarjeta 1',
        )
        client = APIClient()
        client.force_authenticate(self.colaborador)
        resp = client.get(f'/api/capacitacion/ver/bloques/?tema={self.tema_a.id}')
        self.assertEqual(resp.status_code, 200)
        data = next(b for b in resp.data['results'] if b['id'] == bloque.id)
        self.assertEqual(
            (data['imagen_descripcion'], data['imagen_fuente'], data['imagen_fecha']),
            ('Planta', 'Archivo GF', '2025'),
        )
        self.assertEqual(data['bloque_items'][0]['imagen_descripcion'], 'Tarjeta 1')
