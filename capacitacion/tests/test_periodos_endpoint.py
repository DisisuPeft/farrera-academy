from datetime import date

from rest_framework.test import APIClient

from capacitacion.models import Inscripcion, Periodo
from .base import CapacitacionTestBase

URL = '/api/capacitacion/periodos/'


class PeriodoEndpointTests(CapacitacionTestBase):
    def setUp(self):
        self.client = APIClient()

    def test_admin_crea_periodo_de_su_curso(self):
        self.client.force_authenticate(self.admin_a)
        resp = self.client.post(URL, {
            'curso': self.curso_a.id, 'nombre': 'Convocatoria enero',
            'fecha_inicio': '2027-01-10', 'fecha_fin': '2027-02-10',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['estado'], Periodo.Estado.ABIERTO)
        self.assertTrue(Periodo.objects.filter(curso=self.curso_a, nombre='Convocatoria enero').exists())

    def test_fecha_fin_anterior_a_inicio_es_rechazada(self):
        self.client.force_authenticate(self.admin_a)
        resp = self.client.post(URL, {
            'curso': self.curso_a.id, 'nombre': 'Mal', 'fecha_inicio': '2027-02-10', 'fecha_fin': '2027-01-10',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('fecha_fin', resp.data)

    def test_admin_de_otra_empresa_no_crea_periodo_en_curso_ajeno(self):
        self.client.force_authenticate(self.admin_b)
        resp = self.client.post(URL, {
            'curso': self.curso_a.id, 'nombre': 'Intruso', 'fecha_inicio': '2027-01-10',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Periodo.objects.filter(nombre='Intruso').exists())

    def test_admin_de_otra_empresa_no_ve_periodos_ajenos(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='P', fecha_inicio=date(2027, 1, 1))
        self.client.force_authenticate(self.admin_b)
        resp = self.client.get(f'{URL}?pagination=false')
        self.assertNotIn(periodo.id, [p['id'] for p in resp.data])
        self.assertEqual(self.client.get(f'{URL}{periodo.id}/').status_code, 404)

    def test_filtra_por_curso_y_cuenta_inscritos(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='P', fecha_inicio=date(2027, 1, 1))
        Inscripcion.objects.create(colaborador=self.colaborador, curso=self.curso_a, periodo=periodo)
        self.client.force_authenticate(self.admin_a)
        resp = self.client.get(f'{URL}?pagination=false&curso={self.curso_a.id}')
        self.assertEqual([p['id'] for p in resp.data], [periodo.id])
        self.assertEqual(resp.data[0]['total_inscritos'], 1)

    def test_cerrar_periodo(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='P', fecha_inicio=date(2027, 1, 1))
        self.client.force_authenticate(self.admin_a)
        resp = self.client.patch(f'{URL}{periodo.id}/', {'estado': 'cerrado'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        periodo.refresh_from_db()
        self.assertEqual(periodo.estado, Periodo.Estado.CERRADO)

    def test_no_se_puede_eliminar_periodo_con_inscripciones(self):
        periodo = Periodo.objects.create(curso=self.curso_a, nombre='P', fecha_inicio=date(2027, 1, 1))
        Inscripcion.objects.create(colaborador=self.colaborador, curso=self.curso_a, periodo=periodo)
        self.client.force_authenticate(self.admin_a)
        resp = self.client.delete(f'{URL}{periodo.id}/')
        self.assertEqual(resp.status_code, 409)
        self.assertTrue(Periodo.objects.filter(pk=periodo.pk).exists())

    def test_colaborador_sin_rol_no_accede(self):
        self.client.force_authenticate(self.colaborador)
        self.assertEqual(self.client.get(URL).status_code, 403)
