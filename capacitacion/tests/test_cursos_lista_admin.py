from rest_framework.test import APIClient

from capacitacion.models import Curso
from .base import CapacitacionTestBase


class CursosListaAdminTests(CapacitacionTestBase):
    """Lista de cursos del dashboard (/api/capacitacion/cursos/): paginación
    y búsqueda que usa la tabla de "Cursos de Capacitación"."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for i in range(1, 15):
            Curso.objects.create(
                titulo=f'Curso {i:02d}', descripcion='Contenido general',
                status=cls.status_publicado, empresa=cls.empresa_a,
            )
        Curso.objects.create(
            titulo='Ventas consultivas', descripcion='Técnicas de negociación',
            status=cls.status_publicado, empresa=cls.empresa_a,
        )
        Curso.objects.create(
            titulo='Atención', descripcion='Protocolo de VENTAS en piso',
            status=cls.status_publicado, empresa=cls.empresa_a,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin_a)

    def _todos(self):
        return Curso.objects.filter(empresa__in=[self.empresa_a, None]).count()

    def test_page_size_del_cliente_y_segunda_pagina(self):
        total = self._todos()
        r1 = self.client.get('/api/capacitacion/cursos/?page_size=10&page=1')
        r2 = self.client.get('/api/capacitacion/cursos/?page_size=10&page=2')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data['count'], total)
        self.assertEqual(len(r1.data['results']), 10)
        self.assertEqual(len(r2.data['results']), total - 10)
        ids = [c['id'] for c in r1.data['results'] + r2.data['results']]
        self.assertEqual(len(ids), len(set(ids)), 'un curso aparece en dos páginas')

    def test_page_size_tiene_tope(self):
        r = self.client.get('/api/capacitacion/cursos/?page_size=5000')
        self.assertLessEqual(len(r.data['results']), 100)

    def test_orden_por_titulo(self):
        r = self.client.get('/api/capacitacion/cursos/?pagination=false')
        titulos = [c['titulo'] for c in r.data]
        self.assertEqual(titulos, sorted(titulos))

    def test_busqueda_por_titulo_y_descripcion_sin_distinguir_mayusculas(self):
        r = self.client.get('/api/capacitacion/cursos/?search=ventas')
        titulos = sorted(c['titulo'] for c in r.data['results'])
        self.assertEqual(titulos, ['Atención', 'Ventas consultivas'])
        self.assertEqual(r.data['count'], 2)

    def test_busqueda_respeta_el_ambito_de_empresa(self):
        Curso.objects.create(titulo='Ventas B', status=self.status_publicado, empresa=self.empresa_b)
        r = self.client.get('/api/capacitacion/cursos/?search=ventas')
        self.assertNotIn('Ventas B', [c['titulo'] for c in r.data['results']])

    def test_busqueda_sin_resultados(self):
        r = self.client.get('/api/capacitacion/cursos/?search=zzz-no-existe')
        self.assertEqual(r.data['count'], 0)

    def test_filtro_status_sigue_funcionando_junto_a_busqueda(self):
        r = self.client.get(f'/api/capacitacion/cursos/?status={self.status_publicado.id}&search=curso 0')
        self.assertTrue(r.data['count'] >= 9)
