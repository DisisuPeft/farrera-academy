"""R18 (reporte dic 2026): "Mi perfil" muestra los datos de la cuenta, solo lectura."""
from rest_framework.test import APIClient

from .base import CapacitacionTestBase


class R18PerfilTests(CapacitacionTestBase):
    url = '/api/user/me/perfil/'

    def test_requiere_sesion(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)

    def test_devuelve_los_datos_de_la_cuenta_sin_curp_ni_rfc(self):
        self.colaborador.puesto = self.puesto
        self.colaborador.save()
        client = APIClient()
        client.force_authenticate(self.colaborador)
        resp = client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['email'], self.colaborador.email)
        self.assertEqual(resp.data['nombre_completo'], 'Test User')
        self.assertEqual(resp.data['puesto'], 'Puesto')
        self.assertEqual(resp.data['departamento'], 'Depto')
        self.assertEqual(resp.data['dependencia'], 'Dependencia A')
        self.assertEqual(resp.data['empresa'], 'Empresa A')
        self.assertEqual(resp.data['roles'], [])
        self.assertNotIn('curp', resp.data)
        self.assertNotIn('rfc', resp.data)

    def test_usuario_sin_puesto_y_con_roles(self):
        client = APIClient()
        client.force_authenticate(self.admin_a)
        resp = client.get(self.url)
        self.assertIsNone(resp.data['puesto'])
        self.assertIsNone(resp.data['departamento'])
        self.assertEqual(resp.data['roles'], ['Administrador'])

    def test_es_solo_lectura(self):
        client = APIClient()
        client.force_authenticate(self.colaborador)
        self.assertEqual(client.patch(self.url, {'email': 'otro@test.local'}, format='json').status_code, 405)
