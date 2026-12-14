"""
Regresión del "Reporte de áreas de mejora" (Farrera Academy, dic 2026).

Cada clase reproduce un punto del reporte desde el backend. Un test que FALLA
aquí es un bug confirmado; uno que PASA descarta al backend como causa (el
problema está en el frontend o en la infraestructura — ver docstring).
"""
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from catalogos.models import NivelCompetencia, TipoBloqueContenido
from catalogos.models.capacitacion import CategoriaPedagogica
from capacitacion.models import ContenidoBloque, ContenidoBloqueItem, Curso
from competencias.models import Competencia, CompetenciaCurso, CompetenciaPuesto
from .base import CapacitacionTestBase


# Lo que produce el editor TipTap (StarterKit) al escribir dos párrafos:
# un <p> por cada Enter.
HTML_TIPTAP_DOS_PARRAFOS = '<p>Párrafo uno</p><p>Párrafo dos</p>'

# Recorte real de lo que Google Docs pone en el portapapeles (text/html).
HTML_PEGADO_GOOGLE_DOCS = (
    '<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-abc">'
    '<p dir="ltr" style="line-height:1.38;margin-top:0pt;margin-bottom:0pt;">'
    '<span style="font-size:11pt;font-family:Arial;">Primera línea</span></p>'
    '<p dir="ltr" style="line-height:1.38;margin-top:0pt;margin-bottom:0pt;">'
    '<span style="font-size:11pt;font-family:Arial;">Segunda línea</span></p></b>'
)

# Allowlist del frontend (uniGFBeta/app/components/dash/capacitacion/bloques/
# bloque-utils.ts → RICH_TEXT_ALLOWED_TAGS). Si el editor deja pasar un tag que
# el backend borra, el usuario lo ve en pantalla y lo pierde al guardar.
TAGS_PERMITIDOS_FRONTEND = ['p', 'b', 'strong', 'i', 'em', 'u', 'a', 'ul', 'li', 'br']


def _parrafos_separados(html, primero, segundo):
    """True si entre `primero` y `segundo` queda un salto VISIBLE en el navegador.
    Un '\\n' literal no cuenta: en HTML se colapsa a un espacio (bleach convierte
    cada <p> eliminado en '\\n', y en pantalla todo queda en una sola línea)."""
    i, j = html.find(primero), html.find(segundo)
    if i < 0 or j < 0:
        return False
    entre = html[i + len(primero):j]
    return any(sep in entre for sep in ('</p>', '<br'))


class R01aR07SaltosDeLineaTests(CapacitacionTestBase):
    """R01–R07: al "Guardar y cerrar" se pierden los saltos de línea."""

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_texto, orden=1)

    def _patch_texto(self, html):
        resp = self.client.patch(
            f'/api/capacitacion/bloques/{self.bloque.id}/', {'texto': html}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.data['texto']

    def test_dos_parrafos_del_editor_siguen_separados_tras_guardar(self):
        texto = self._patch_texto(HTML_TIPTAP_DOS_PARRAFOS)
        self.assertTrue(
            _parrafos_separados(texto, 'Párrafo uno', 'Párrafo dos'),
            f'Los párrafos quedaron pegados al guardar: {texto!r}',
        )

    def test_texto_pegado_de_google_docs_conserva_saltos(self):
        texto = self._patch_texto(HTML_PEGADO_GOOGLE_DOCS)
        self.assertTrue(
            _parrafos_separados(texto, 'Primera línea', 'Segunda línea'),
            f'Se perdió el salto de línea del contenido pegado: {texto!r}',
        )

    def test_texto_de_items_tarjetas_paneles_conserva_parrafos(self):
        item = ContenidoBloqueItem.objects.create(
            bloque=self.bloque, orden=1, texto=HTML_TIPTAP_DOS_PARRAFOS,
        )
        item.refresh_from_db()
        self.assertTrue(
            _parrafos_separados(item.texto, 'Párrafo uno', 'Párrafo dos'),
            f'Los párrafos del ítem quedaron pegados: {item.texto!r}',
        )

    def test_backend_conserva_todo_tag_que_el_editor_permite(self):
        for tag in TAGS_PERMITIDOS_FRONTEND:
            with self.subTest(tag=tag):
                html = '<br>' if tag == 'br' else f'<{tag}>x</{tag}>'
                if tag == 'li':
                    html = '<ul><li>x</li></ul>'
                if tag == 'a':
                    html = '<a href="https://ejemplo.com">x</a>'
                texto = self._patch_texto(html)
                self.assertIn(f'<{tag}', texto, f'El backend elimina <{tag}> que el editor sí permite')

    def test_listas_numeradas_pegadas_se_conservan(self):
        texto = self._patch_texto('<ol><li>Uno</li><li>Dos</li></ol>')
        self.assertIn('<ol>', texto, f'La lista numerada se pierde al guardar: {texto!r}')

    def test_sigue_eliminando_script(self):
        """Salvaguarda: cualquier corrección de los tests anteriores no debe abrir XSS."""
        texto = self._patch_texto('<p onclick="x()">a</p><script>alert(1)</script>')
        self.assertNotIn('<script', texto)
        self.assertNotIn('onclick', texto)


class R08EnlacesTests(CapacitacionTestBase):
    """R08: enlaces. El backend ya los acepta; si no se pueden insertar, es UI."""

    def test_enlace_http_se_conserva(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1,
            texto='<p>Ver <a href="https://farrera.mx">sitio</a></p>',
        )
        self.assertIn('href="https://farrera.mx"', bloque.texto)


class R09R10SubidaDeVideoTests(CapacitacionTestBase):
    """R09/R10: al subir un MP4 y guardar, el video desaparece."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tipo_video = TipoBloqueContenido.objects.create(
            nombre='Video', codigo='video-test', categoria=CategoriaPedagogica.CONTENIDO,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)
        self.bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_video, orden=1)

    def _subir(self, nombre, **extra):
        mp4 = SimpleUploadedFile(nombre, b'\x00\x00\x00\x18ftypmp42' + b'0' * 64, content_type='video/mp4')
        return self.client.patch(
            f'/api/capacitacion/bloques/{self.bloque.id}/',
            {'video_archivo': mp4, **extra}, format='multipart',
        )

    def test_mp4_se_guarda_y_se_devuelve(self):
        resp = self._subir('intro.mp4')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['video_archivo'], 'El backend no devolvió el archivo de video')
        self.bloque.refresh_from_db()
        self.assertTrue(self.bloque.video_archivo.name.endswith('.mp4'))

    def test_mp4_con_nombre_largo_se_acepta(self):
        """Los MP4 exportados suelen traer nombres largos; FileField usa max_length=100
        por defecto (incluye la carpeta 'capacitacion/videos/')."""
        nombre = 'Curso_Induccion_GF_Modulo_1_Tema_3_Bienvenida_a_Grupo_Farrera_version_final_revisada_1080p.mp4'
        resp = self._subir(nombre)
        self.assertEqual(resp.status_code, 200, f'Rechazado: {resp.data}')

    def test_respuesta_del_editor_permite_previsualizar_el_video(self):
        """El editor arma su vista previa con `toBloqueContenido()` (bloques-section.tsx),
        que fija `video_stream_url: null` porque el serializer de admin no lo expone.
        Resultado: tras subir un MP4 el bloque se ve vacío en el editor."""
        resp = self._subir('intro.mp4')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn('video_stream_url', resp.data)
        self.assertTrue(resp.data['video_stream_url'])

    def test_colaborador_recibe_url_de_stream(self):
        self._subir('intro.mp4')
        self.client.force_authenticate(self.colaborador)
        resp = self.client.get(f'/api/capacitacion/ver/bloques/{self.bloque.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['video_stream_url'])

    def test_guardar_texto_despues_no_borra_el_video(self):
        """Tras subir, el siguiente "Guardar" manda JSON con video_url='' — no debe vaciar el archivo."""
        self._subir('intro.mp4')
        resp = self.client.patch(
            f'/api/capacitacion/bloques/{self.bloque.id}/',
            {'texto': '<p>hola</p>', 'video_url': ''}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['video_archivo'])


class R11TextoConVideoTests(CapacitacionTestBase):
    """R11: el backend ya guarda `texto` en cualquier bloque; el campo falta en el editor."""

    def test_bloque_de_video_acepta_texto(self):
        tipo = TipoBloqueContenido.objects.create(
            nombre='Texto con video', codigo='texto-video-test', categoria=CategoriaPedagogica.CONTENIDO,
        )
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=tipo, orden=1, texto='<b>Intro</b>', video_url='https://youtu.be/x',
        )
        bloque.refresh_from_db()
        self.assertIn('<b>Intro</b>', bloque.texto)


class R12VistaDePlataformaTests(CapacitacionTestBase):
    """R12: la Vista de plataforma (mis-cursos-dash.tsx → /mis-cursos/) solo muestra
    'Análisis de Datos'; los cursos nuevos no aparecen."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        nivel = NivelCompetencia.objects.create(nombre='Requerida', codigo='requerida-r12', orden=1)
        competencia = Competencia.objects.create(nombre='Datos', codigo='datos-r12')
        cls.curso_con_competencia = Curso.objects.create(
            titulo='Análisis de Datos', status=cls.status_publicado, empresa=cls.empresa_a,
        )
        CompetenciaCurso.objects.create(competencia=competencia, curso=cls.curso_con_competencia, nivel=nivel)
        CompetenciaPuesto.objects.create(competencia=competencia, puesto=cls.puesto, nivel=nivel)
        cls.curso_nuevo = Curso.objects.create(
            titulo='Curso de Inducción GF', status=cls.status_publicado, empresa=cls.empresa_a,
        )
        cls.admin_a.puesto = cls.puesto
        cls.admin_a.save()

    def _ids(self, resp):
        data = resp.data['results'] if isinstance(resp.data, dict) else resp.data
        return {c['id'] for c in data}

    def test_curso_nuevo_aparece_en_vista_de_plataforma(self):
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.get('/api/capacitacion/mis-cursos/?pagination=false')
        self.assertEqual(resp.status_code, 200)
        ids = self._ids(resp)
        self.assertIn(self.curso_con_competencia.id, ids)
        self.assertIn(
            self.curso_nuevo.id, ids,
            '/mis-cursos/ solo lista cursos ligados a una competencia del puesto del usuario',
        )

    def test_admin_no_ve_cursos_de_otra_empresa(self):
        curso_b = Curso.objects.create(titulo='Curso de B', status=self.status_publicado, empresa=self.empresa_b)
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.get('/api/capacitacion/mis-cursos/?pagination=false')
        self.assertNotIn(curso_b.id, self._ids(resp))

    def test_colaborador_sigue_viendo_solo_cursos_de_su_puesto(self):
        self.colaborador.puesto = self.puesto
        self.colaborador.save()
        client = APIClient()
        client.force_authenticate(self.colaborador)
        resp = client.get('/api/capacitacion/mis-cursos/?pagination=false')
        self.assertEqual(self._ids(resp), {self.curso_con_competencia.id})

    def test_catalogo_completo_si_trae_el_curso_nuevo(self):
        """Control: /ver/cursos/ sí lo trae — sirve como fuente para la vista de revisión."""
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.get('/api/capacitacion/ver/cursos/?pagination=false')
        self.assertIn(self.curso_nuevo.id, self._ids(resp))


class R13PermisosEntreAdministradoresTests(CapacitacionTestBase):
    """R13: dos usuarios del editor ven acciones distintas. Con el scoping por
    empresa, un Administrador NO superusuario no ve los cursos de otra empresa,
    y el superusuario ve todo. Estos tests documentan esa diferencia."""

    def test_admin_de_otra_empresa_no_ve_el_curso(self):
        client = APIClient()
        client.force_authenticate(self.admin_b)
        resp = client.get(f'/api/capacitacion/cursos/{self.curso_a.id}/')
        self.assertEqual(resp.status_code, 404)

    def test_superusuario_ve_el_curso(self):
        client = APIClient()
        client.force_authenticate(self.superuser)
        resp = client.get(f'/api/capacitacion/cursos/{self.curso_a.id}/')
        self.assertEqual(resp.status_code, 200)

    def test_usuario_sin_rol_administrador_no_puede_editar(self):
        client = APIClient()
        client.force_authenticate(self.colaborador)
        resp = client.patch(f'/api/capacitacion/cursos/{self.curso_a.id}/', {'titulo': 'x'}, format='json')
        self.assertEqual(resp.status_code, 403)
