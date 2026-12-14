"""Reporte de áreas de mejora (dic 2026): R14 medidas de imagen, R15 bloque
"Solo imagen", R16 bloque "Verdadero o falso" y R17 avisos automáticos."""
import io
import os
from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from catalogos.models import TipoBloqueContenido, TipoEvaluacion
from catalogos.models.capacitacion import CategoriaPedagogica
from capacitacion.models import (
    ContenidoBloque, ContenidoBloqueItem, ContenidoBloqueOpcion, Evaluacion, Inscripcion, Periodo,
    ResultadoEvaluacion,
)
from capacitacion.services.inscripcion_service import InscripcionService
from .base import CapacitacionTestBase


def _imagen(nombre='foto.png', formato='PNG', lado=10, ruido=False):
    datos = io.BytesIO()
    if ruido:  # incomprimible: pesa ~3 bytes por píxel
        Image.frombytes('RGB', (lado, lado), os.urandom(lado * lado * 3)).save(datos, formato)
    else:
        Image.new('RGB', (lado, lado), 'white').save(datos, formato)
    return SimpleUploadedFile(nombre, datos.getvalue(), content_type=f'image/{formato.lower()}')


def _tipo(codigo, nombre, categoria=CategoriaPedagogica.CONTENIDO):
    return TipoBloqueContenido.objects.get_or_create(
        codigo=codigo, defaults={'nombre': nombre, 'categoria': categoria},
    )[0]


class R14MedidasDeImagenTests(CapacitacionTestBase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.tarjetas = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=_tipo('texto-tarjetas', 'Tarjetas'), orden=1,
        )
        self.item = ContenidoBloqueItem.objects.create(bloque=self.tarjetas, orden=1)

    def _subir_a_tarjeta(self, archivo, campo='imagen_archivo'):
        prefijo = campo.replace('_archivo', '')
        return self.client.patch(f'/api/capacitacion/bloque-items/{self.item.id}/', {
            campo: archivo, f'{prefijo}_descripcion': 'Foto',
        }, format='multipart')

    def test_imagen_de_tarjeta_que_supera_1_mb_se_rechaza_con_la_recomendacion(self):
        resp = self._subir_a_tarjeta(_imagen(lado=700, ruido=True))
        self.assertEqual(resp.status_code, 400)
        mensaje = resp.data['imagen_archivo'][0]
        self.assertIn('el máximo para «Tarjeta» es 1 MB', mensaje)
        self.assertIn('800 × 600 px (4:3)', mensaje)

    def test_la_segunda_imagen_de_la_tarjeta_tiene_el_mismo_limite(self):
        resp = self._subir_a_tarjeta(_imagen(lado=700, ruido=True), campo='imagen_reverso_archivo')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('imagen_reverso_archivo', resp.data)

    def test_imagen_dentro_del_limite_se_acepta(self):
        self.assertEqual(self._subir_a_tarjeta(_imagen()).status_code, 200)

    def test_formato_distinto_de_jpg_png_webp_se_rechaza(self):
        resp = self._subir_a_tarjeta(_imagen('anim.gif', 'GIF'))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('Formato no permitido', resp.data['imagen_archivo'][0])

    def test_jpg_y_webp_se_aceptan(self):
        self.assertEqual(self._subir_a_tarjeta(_imagen('a.jpg', 'JPEG')).status_code, 200)
        self.assertEqual(self._subir_a_tarjeta(_imagen('a.webp', 'WEBP')).status_code, 200)

    def test_el_limite_depende_del_tipo_de_bloque(self):
        # 1.4 MB: demasiado para una tarjeta (1 MB), válido en "Texto con imagen" (2 MB)
        archivo = _imagen(lado=690, ruido=True)
        self.assertGreater(archivo.size, 1024 * 1024)
        resp = self.client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': _tipo('texto-imagen', 'Texto con imagen').id, 'orden': 2,
            'imagen_archivo': archivo, 'imagen_descripcion': 'Foto',
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)


    def test_panel_es_compacto_4_3_y_presentacion_16_9(self):
        # Reporte, apartado 4 (opción B): paneles en formato compacto, presentación horizontal.
        from capacitacion.medidas_imagen import medida_para, recomendacion
        self.assertEqual(medida_para('texto-paneles')['proporcion'], '4:3')
        self.assertIn('1280 × 960 px (4:3)', recomendacion(medida_para('texto-paneles')))
        self.assertEqual(medida_para('texto-presentacion')['proporcion'], '16:9')


class R15SoloImagenTests(CapacitacionTestBase):
    def test_el_catalogo_incluye_el_bloque_solo_imagen(self):
        call_command('seed_tipos_bloque', stdout=io.StringIO())
        tipo = TipoBloqueContenido.objects.get(codigo='solo-imagen')
        self.assertEqual(tipo.nombre, 'Solo imagen')

    def test_solo_imagen_exige_pie_y_acepta_3_mb(self):
        client = APIClient()
        client.force_authenticate(self.admin_a)
        tipo = _tipo('solo-imagen', 'Solo imagen')
        url = '/api/capacitacion/bloques/'
        sin_pie = client.post(url, {'tema': self.tema_a.id, 'tipo': tipo.id, 'orden': 1,
                                    'imagen_url': 'https://ejemplo.test/a.png'}, format='json')
        self.assertEqual(sin_pie.status_code, 400)
        archivo = _imagen(lado=950, ruido=True)  # ~2.6 MB
        self.assertGreater(archivo.size, 2 * 1024 * 1024)
        resp = client.post(url, {'tema': self.tema_a.id, 'tipo': tipo.id, 'orden': 1,
                                 'imagen_archivo': archivo, 'imagen_descripcion': 'Planta'}, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.data)


class R16VerdaderoFalsoTests(CapacitacionTestBase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.tipo_vf = _tipo('verdadero-falso', 'Verdadero o falso', CategoriaPedagogica.EVALUACION)

    def _crear(self, **extra):
        return self.client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_vf.id, 'orden': 1,
            'texto': '<p>El casco es obligatorio en planta.</p>', **extra,
        }, format='json')

    def test_crear_genera_las_dos_opciones_y_marca_la_correcta(self):
        resp = self._crear(respuesta_verdadero=True, explicacion='  Lo exige la norma NOM-017.  ')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual([(o['texto'], o['es_correcta']) for o in resp.data['opciones']],
                         [('Verdadero', True), ('Falso', False)])
        self.assertIs(resp.data['respuesta_verdadero'], True)
        self.assertEqual(resp.data['explicacion'], 'Lo exige la norma NOM-017.')

    def test_cambiar_la_respuesta_deja_una_sola_correcta(self):
        bloque_id = self._crear(respuesta_verdadero=True).data['id']
        resp = self.client.patch(f'/api/capacitacion/bloques/{bloque_id}/', {'respuesta_verdadero': False}, format='json')
        self.assertIs(resp.data['respuesta_verdadero'], False)
        self.assertEqual(
            list(ContenidoBloqueOpcion.objects.filter(bloque_id=bloque_id, es_correcta=True).values_list('texto', flat=True)),
            ['Falso'],
        )
        # editar otro campo no toca la respuesta ni duplica opciones
        self.client.patch(f'/api/capacitacion/bloques/{bloque_id}/', {'texto': '<p>Otra</p>'}, format='json')
        self.assertEqual(ContenidoBloqueOpcion.objects.filter(bloque_id=bloque_id).count(), 2)
        self.assertEqual(ContenidoBloqueOpcion.objects.get(bloque_id=bloque_id, es_correcta=True).texto, 'Falso')

    def test_sin_respuesta_elegida_queda_sin_correcta(self):
        self.assertIsNone(self._crear().data['respuesta_verdadero'])

    def test_la_explicacion_no_admite_html(self):
        resp = self._crear(explicacion='<b>Norma</b><script>x()</script>')
        self.assertEqual(resp.data['explicacion'], 'Normax()')

    def test_otros_tipos_no_generan_opciones(self):
        resp = self.client.post('/api/capacitacion/bloques/', {
            'tema': self.tema_a.id, 'tipo': self.tipo_texto.id, 'orden': 1, 'respuesta_verdadero': True,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['opciones'], [])
        self.assertIsNone(resp.data['respuesta_verdadero'])

    def test_el_colaborador_ve_la_pregunta_sin_respuesta_y_al_responder_recibe_acierto_y_explicacion(self):
        bloque_id = self._crear(respuesta_verdadero=False, explicacion='Solo en zonas marcadas.').data['id']
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='C1', fecha_inicio=date(2026, 1, 1))
        InscripcionService.crear(colaborador=self.colaborador, periodo=periodo)
        colab = APIClient()
        colab.force_authenticate(self.colaborador)

        bloque = next(b for b in colab.get(f'/api/capacitacion/ver/bloques/?tema={self.tema_a.id}').data['results']
                      if b['id'] == bloque_id)
        self.assertNotIn('explicacion', bloque)
        self.assertNotIn('respuesta_verdadero', bloque)
        self.assertEqual([set(o) for o in bloque['opciones']], [{'id', 'orden', 'texto'}] * 2)
        verdadero, falso = bloque['opciones']

        resp = colab.post('/api/capacitacion/mis-respuestas-bloque/',
                          {'bloque': bloque_id, 'opcion_seleccionada': verdadero['id']}, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertIs(resp.data['es_correcta'], False)
        self.assertEqual(resp.data['explicacion'], 'Solo en zonas marcadas.')
        self.assertEqual(resp.data['opcion_correcta'], falso['id'])

        resp = colab.post('/api/capacitacion/mis-respuestas-bloque/',
                          {'bloque': bloque_id, 'opcion_seleccionada': falso['id']}, format='json')
        self.assertIs(resp.data['es_correcta'], True)


class R17AvisosTests(CapacitacionTestBase):
    url = '/api/capacitacion/mis-avisos/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)  # ve los cursos de su empresa

    def _avisos(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        return resp.data

    def test_requiere_sesion(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)

    def test_curso_disponible_hasta_que_se_inscribe(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='Enero', fecha_inicio=date(2026, 1, 1))
        avisos = self._avisos()
        self.assertEqual(avisos['no_leidos'], 1)
        aviso = avisos['results'][0]
        self.assertEqual(aviso['tipo'], 'curso_disponible')
        self.assertEqual(aviso['mensaje'], 'Ya puedes inscribirte a «Curso de A» (Enero).')
        self.assertEqual(aviso['enlace'], f'/plataforma/curso/{self.curso_a.id}')
        self.assertFalse(aviso['leido'])

        InscripcionService.crear(colaborador=self.admin_a, periodo=periodo)
        self.assertEqual([a['tipo'] for a in self._avisos()['results']], [])

    def test_convocatorias_cerradas_o_vencidas_no_se_anuncian(self):
        Periodo.objects.create(curso=self.curso_a, nombre='Cerrada', fecha_inicio=date(2026, 1, 1),
                               estado=Periodo.Estado.CERRADO)
        Periodo.objects.create(curso=self.curso_a, nombre='Vencida', fecha_inicio=date(2025, 1, 1),
                               fecha_fin=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self._avisos()['results'], [])

    def test_no_anuncia_cursos_de_otra_empresa(self):
        from capacitacion.models import Curso
        otro = Curso.objects.create(titulo='Curso de B', status=self.status_publicado, empresa=self.empresa_b)
        Periodo.objects.create(curso=otro, nombre='B', fecha_inicio=date(2026, 1, 1))
        self.assertEqual(self._avisos()['results'], [])

    def test_convocatoria_por_cerrar(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='Dic', fecha_inicio=date(2026, 1, 1),
                                         fecha_fin=timezone.localdate() + timedelta(days=3))
        InscripcionService.crear(colaborador=self.admin_a, periodo=periodo)
        [aviso] = self._avisos()['results']
        self.assertEqual(aviso['tipo'], 'convocatoria_por_cerrar')
        self.assertIn('«Curso de A» cierra el', aviso['mensaje'])

    def test_curso_completado_y_resultado_de_evaluacion(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='Ene', fecha_inicio=date(2026, 1, 1))
        inscripcion = InscripcionService.crear(colaborador=self.admin_a, periodo=periodo)
        Inscripcion.objects.filter(pk=inscripcion.pk).update(completado_at=timezone.now())
        evaluacion = Evaluacion.objects.create(
            titulo='Examen final', tipo=TipoEvaluacion.objects.create(nombre='Final', codigo='final-avisos'),
            curso=self.curso_a, puntaje_minimo=80,
        )
        ResultadoEvaluacion.objects.create(inscripcion=inscripcion, evaluacion=evaluacion, correctas=7, total=10)
        avisos = {a['tipo']: a for a in self._avisos()['results']}
        self.assertEqual(avisos['curso_completado']['mensaje'], 'Terminaste «Curso de A». ¡Felicidades!')
        self.assertEqual(avisos['resultado_evaluacion']['titulo'], 'Evaluación no aprobada')
        self.assertEqual(avisos['resultado_evaluacion']['mensaje'], 'Obtuviste 70% en «Examen final» (7 de 10).')

    def test_marcar_leidos_y_un_aviso_nuevo_vuelve_a_contar(self):
        Periodo.objects.create(curso=self.curso_a, nombre='Uno', fecha_inicio=date(2026, 1, 1))
        self.assertEqual(self.client.post(f'{self.url}marcar-leidos/').status_code, 204)
        avisos = self._avisos()
        self.assertEqual(avisos['no_leidos'], 0)
        self.assertTrue(avisos['results'][0]['leido'])

        Periodo.objects.create(curso=self.curso_a, nombre='Dos', fecha_inicio=date(2026, 2, 1))
        avisos = self._avisos()
        self.assertEqual(avisos['no_leidos'], 1)
        self.assertEqual(avisos['results'][0]['mensaje'], 'Ya puedes inscribirte a «Curso de A» (Dos).')

    def test_los_avisos_son_de_cada_usuario(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='Ene', fecha_inicio=date(2026, 1, 1))
        inscripcion = InscripcionService.crear(colaborador=self.colaborador, periodo=periodo)
        Inscripcion.objects.filter(pk=inscripcion.pk).update(completado_at=timezone.now())
        tipos = [a['tipo'] for a in self._avisos()['results']]
        self.assertNotIn('curso_completado', tipos)
