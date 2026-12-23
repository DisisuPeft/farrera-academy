import io
import os
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import F
from django.test import TestCase

from capacitacion.models import Curso, Inscripcion, Periodo, ProgresoTema, ResultadoEvaluacion
from catalogos.models import CatalogStatus, NivelCompetencia, TipeTema, TipoBloqueContenido, TipoEvaluacion
from competencias.models import CompetenciaColaborador
from sistema.models import Dependencia, Empresa, Modulo, Pestania
from user.models import Role, UserCustomize

ADMIN = {
    'SEED_ADMIN_NUM_COLAB': '4321',
    'SEED_ADMIN_EMAIL': 'admin@test.local',
    'SEED_ADMIN_PASSWORD': 'Clave-Larga-9182',
    'SEED_ADMIN_NOMBRE': 'Ada',
    'SEED_ADMIN_APELLIDO_PATERNO': 'Prueba',
    'SEED_ADMIN_CURP': 'PRUEBA000000XXXX01',
    'SEED_ADMIN_RFC': 'PRU000000XX1',
}


def ejecutar(comando, env=None, **opciones):
    limpio = {k: v for k, v in os.environ.items() if not k.startswith('SEED_')}
    with mock.patch.dict(os.environ, {**limpio, **(env or {})}, clear=True):
        call_command(comando, stdout=io.StringIO(), **opciones)


class SeedInicialTests(TestCase):
    def test_carga_lo_minimo_sin_datos_falsos(self):
        ejecutar('seed_inicial', ADMIN)
        for modelo in (CatalogStatus, TipeTema, TipoEvaluacion, NivelCompetencia, TipoBloqueContenido, Pestania):
            self.assertTrue(modelo.objects.exists(), modelo.__name__)
        self.assertTrue(Role.objects.get(nombre='Administrador').permission.exists())
        self.assertFalse(Curso.objects.exists())

        admin = UserCustomize.objects.get()
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password(ADMIN['SEED_ADMIN_PASSWORD']))
        self.assertTrue(admin.roles.filter(nombre='Administrador').exists())

    def test_repetirlo_no_duplica_ni_pisa_ediciones(self):
        ejecutar('seed_inicial', ADMIN)
        modelos = (CatalogStatus, NivelCompetencia, TipoBloqueContenido, Role, Empresa, Dependencia,
                   Modulo, Pestania, UserCustomize)
        antes = [m.objects.count() for m in modelos]
        Empresa.objects.update(razon_social='Renombrada')
        CatalogStatus.objects.filter(codigo='borrador').update(nombre='En edición')

        ejecutar('seed_inicial', {**ADMIN, 'SEED_ADMIN_PASSWORD': 'Otra-Clave-7711'})

        self.assertEqual([m.objects.count() for m in modelos], antes)
        self.assertEqual(Empresa.objects.get().razon_social, 'Renombrada')
        self.assertEqual(CatalogStatus.objects.get(codigo='borrador').nombre, 'En edición')
        self.assertTrue(UserCustomize.objects.get().check_password(ADMIN['SEED_ADMIN_PASSWORD']))

    def test_sin_variables_no_crea_superusuario(self):
        ejecutar('seed_inicial')
        self.assertFalse(UserCustomize.objects.exists())
        self.assertTrue(Dependencia.objects.exists())

    def test_variables_incompletas_fallan_y_no_dejan_nada(self):
        incompleto = {k: v for k, v in ADMIN.items() if k != 'SEED_ADMIN_CURP'}
        with self.assertRaisesMessage(CommandError, 'SEED_ADMIN_CURP'):
            ejecutar('seed_inicial', incompleto)
        self.assertFalse(Empresa.objects.exists())

    def test_datos_invalidos_dan_error_legible(self):
        with self.assertRaisesMessage(CommandError, 'Superusuario inválido'):
            ejecutar('seed_inicial', {**ADMIN, 'SEED_ADMIN_EMAIL': 'no-es-correo'})


class SeedFakeDataTests(TestCase):
    def test_se_niega_con_debug_desactivado(self):
        with self.settings(DEBUG=False), self.assertRaisesMessage(CommandError, 'seed_inicial'):
            ejecutar('seed_fake_data')
        self.assertFalse(UserCustomize.objects.exists())

    def test_genera_progreso_coherente_con_los_periodos(self):
        ejecutar('seed_fake_data', forzar=True)
        self.assertTrue(ProgresoTema.objects.exists())
        self.assertTrue(ResultadoEvaluacion.objects.exists())
        self.assertFalse(Inscripcion.objects.exclude(curso=F('periodo__curso')).exists())

        completadas = Inscripcion.objects.filter(completado_at__isnull=False)
        self.assertTrue(completadas.exists())
        self.assertFalse(completadas.filter(completado_at__lte=F('inscrito_at')).exists())
        self.assertTrue(CompetenciaColaborador.objects.filter(origen__in=completadas).exists())

    def test_funciona_despues_de_seed_inicial(self):
        ejecutar('seed_inicial', ADMIN)
        ejecutar('seed_fake_data', forzar=True)
        self.assertEqual(Empresa.objects.count(), 1)
        self.assertTrue(Inscripcion.objects.exists())

    def test_flush_reemplaza_los_datos(self):
        ejecutar('seed_fake_data', forzar=True)
        ejecutar('seed_fake_data', forzar=True, flush=True)
        self.assertEqual(Curso.objects.count(), 6)
        self.assertEqual(Periodo.objects.count(), 6)
        self.assertTrue(Role.objects.get(nombre='Administrador').permission.exists())

    def test_flush_se_revierte_si_la_generacion_falla(self):
        ejecutar('seed_fake_data', forzar=True)
        ids = set(Curso.objects.values_list('id', flat=True))
        ruta = 'common.management.commands.seed_fake_data.Command.seed_progreso'
        with mock.patch(ruta, side_effect=RuntimeError), self.assertRaises(RuntimeError):
            ejecutar('seed_fake_data', forzar=True, flush=True)
        self.assertEqual(set(Curso.objects.values_list('id', flat=True)), ids)
