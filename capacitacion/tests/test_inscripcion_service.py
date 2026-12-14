import threading
import time
from datetime import date

from django.db import connection, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from django.utils import timezone

from catalogos.models import CatalogStatus
from capacitacion.models import Curso, Inscripcion, Periodo
from capacitacion.services.inscripcion_service import (
    InscripcionDuplicada,
    InscripcionService,
    PeriodoNoAbierto,
)
from capacitacion.tests.base import CapacitacionTestBase, hacer_usuario
from sistema.models import Dependencia, Empresa


class InscripcionServiceCrearTests(CapacitacionTestBase):
    def setUp(self):
        self.periodo_abierto = Periodo.objects.create(
            curso=self.curso_a, nombre='Convocatoria abierta', fecha_inicio=date(2026, 1, 1),
            estado=Periodo.Estado.ABIERTO,
        )
        self.periodo_cerrado = Periodo.objects.create(
            curso=self.curso_a, nombre='Convocatoria cerrada', fecha_inicio=date(2025, 1, 1),
            estado=Periodo.Estado.CERRADO,
        )

    def test_rechaza_periodo_cerrado(self):
        resultado = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_cerrado)
        self.assertIsInstance(resultado, PeriodoNoAbierto)
        self.assertFalse(Inscripcion.objects.filter(colaborador=self.colaborador).exists())

    def test_rechaza_duplicado_al_mismo_periodo(self):
        primera = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_abierto)
        self.assertIsInstance(primera, Inscripcion)

        segunda = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_abierto)
        self.assertIsInstance(segunda, InscripcionDuplicada)
        self.assertEqual(Inscripcion.objects.filter(colaborador=self.colaborador).count(), 1)

    def test_curso_queda_copiado_del_periodo(self):
        inscripcion = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_abierto)
        self.assertIsInstance(inscripcion, Inscripcion)
        self.assertEqual(inscripcion.curso_id, self.periodo_abierto.curso_id)
        self.assertIsNone(inscripcion.completado_at)


@skipUnlessDBFeature('has_select_for_update')
class ConcurrenciaTest(TransactionTestCase):
    """T005: dos hilos reales (conexiones de BD separadas) intentan crear la
    misma Inscripcion (colaborador, periodo) a la vez. Como máximo una debe
    tener éxito — esto exige bloqueo real (select_for_update), no solo un
    chequeo secuencial de existencia.

    Solo corre en bases con bloqueo de filas (PostgreSQL, la de producción).
    En SQLite select_for_update no bloquea nada y el segundo hilo choca con
    'database table is locked': la prueba fallaba o pasaba al azar sin medir
    el bloqueo que dice verificar."""

    def setUp(self):
        self.empresa = Empresa.objects.create(razon_social='Empresa Concurrencia', slug='empresa-concurrencia')
        self.dependencia = Dependencia.objects.create(nombre='Dependencia Concurrencia', empresa=self.empresa)
        self.status_publicado = CatalogStatus.objects.create(
            nombre='Publicado', codigo='publicado-concurrencia',
        )
        self.colaborador = hacer_usuario(self.dependencia)
        self.curso = Curso.objects.create(
            titulo='Curso Concurrencia', status=self.status_publicado, empresa=self.empresa,
        )
        self.periodo = Periodo.objects.create(
            curso=self.curso, nombre='Convocatoria concurrencia', fecha_inicio=date(2026, 1, 1),
        )

    # Tiempo máximo de toda la carrera. Si un hilo queda bloqueado (p.ej. sin
    # el select_for_update del servicio), la prueba falla en vez de colgar la
    # suite; en PostgreSQL además cada sentencia se corta a los
    # LIMITE_BD_SEGUNDOS, para que el hilo suelte sus bloqueos y el
    # TransactionTestCase pueda limpiar la base al terminar.
    LIMITE_SEGUNDOS = 15
    LIMITE_BD_SEGUNDOS = 10

    def test_como_maximo_una_inscripcion_exitosa_bajo_concurrencia_real(self):
        resultados = []
        errores = []
        barrera = threading.Barrier(2)

        def intentar():
            try:
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute(f"SET lock_timeout = '{self.LIMITE_BD_SEGUNDOS}s'")
                        cursor.execute(f"SET statement_timeout = '{self.LIMITE_BD_SEGUNDOS}s'")
                barrera.wait(timeout=5)
                resultado = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo)
                resultados.append(resultado)
            except Exception as exc:  # se reporta en el fallo de la prueba
                errores.append(repr(exc))
            finally:
                connection.close()

        # daemon: un hilo que nunca termina no impide que el proceso de
        # pruebas salga.
        hilos = [threading.Thread(target=intentar, daemon=True) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        limite = time.monotonic() + self.LIMITE_SEGUNDOS
        for hilo in hilos:
            hilo.join(timeout=max(0, limite - time.monotonic()))

        colgados = sum(hilo.is_alive() for hilo in hilos)
        if colgados:
            self.fail(
                f'{colgados} hilo(s) siguen bloqueados después de {self.LIMITE_SEGUNDOS}s: '
                'crear() no debe quedar esperando indefinidamente a la otra inscripción '
                f'(errores de los demás hilos: {errores or "ninguno"})',
            )

        self.assertEqual(
            len(resultados), 2,
            'un hilo no llegó a devolver resultado: crear() debe absorber la '
            'IntegrityError de la carrera y devolver InscripcionDuplicada(), '
            f'nunca dejar que una excepción se propague fuera del hilo (errores: {errores})',
        )
        exitosos = [r for r in resultados if isinstance(r, Inscripcion)]
        self.assertEqual(len(exitosos), 1)
        self.assertEqual(
            Inscripcion.objects.filter(colaborador=self.colaborador, periodo=self.periodo).count(), 1,
        )

    def test_no_inscribe_en_un_periodo_que_se_esta_cerrando(self):
        """Lo que solo el bloqueo protege (la restricción de unicidad no):
        mientras otra transacción está cerrando el periodo, crear() debe
        ESPERAR a que termine y entonces ver el periodo cerrado. Sin
        select_for_update, crear() lee el estado anterior ('abierto') y deja
        una inscripción en un periodo ya cerrado.

        Sin pausas fijas: la prueba consulta pg_stat_activity hasta ver que el
        hilo de la inscripción está esperando un bloqueo (con bloqueo) o que
        ya terminó (sin bloqueo)."""
        if connection.vendor != 'postgresql':
            self.skipTest('la espera por bloqueo se observa en pg_stat_activity (PostgreSQL)')

        cerrando = threading.Event()
        soltar = threading.Event()
        inscripcion_pid = []
        resultados = []
        errores = []

        def limitar_sentencias():
            with connection.cursor() as cursor:
                cursor.execute(f"SET lock_timeout = '{self.LIMITE_BD_SEGUNDOS}s'")
                cursor.execute(f"SET statement_timeout = '{self.LIMITE_BD_SEGUNDOS}s'")

        def cerrar_periodo():
            # Transacción que cierra el periodo y lo mantiene bloqueado hasta
            # que la prueba la deja confirmar.
            try:
                limitar_sentencias()
                with transaction.atomic():
                    periodo = Periodo.objects.select_for_update().get(pk=self.periodo.pk)
                    periodo.estado = Periodo.Estado.CERRADO
                    periodo.save(update_fields=['estado'])
                    cerrando.set()
                    soltar.wait(timeout=self.LIMITE_SEGUNDOS)
            except Exception as exc:
                errores.append(f'cierre: {exc!r}')
                cerrando.set()
            finally:
                connection.close()

        def inscribir():
            try:
                limitar_sentencias()
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    inscripcion_pid.append(cursor.fetchone()[0])
                resultados.append(
                    InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo),
                )
            except Exception as exc:
                errores.append(f'inscripción: {exc!r}')
            finally:
                connection.close()

        cierre = threading.Thread(target=cerrar_periodo, daemon=True)
        cierre.start()
        self.assertTrue(cerrando.wait(timeout=self.LIMITE_SEGUNDOS), 'el cierre del periodo no empezó')
        self.assertEqual(errores, [])

        inscripcion = threading.Thread(target=inscribir, daemon=True)
        inscripcion.start()

        # Esperar a que la inscripción termine o quede esperando el bloqueo.
        esperaba_bloqueo = False
        limite = time.monotonic() + self.LIMITE_SEGUNDOS
        while time.monotonic() < limite and inscripcion.is_alive():
            if inscripcion_pid:
                with connection.cursor() as cursor:
                    cursor.execute(
                        'SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s',
                        [inscripcion_pid[0]],
                    )
                    fila = cursor.fetchone()
                if fila and fila[0] == 'Lock':
                    esperaba_bloqueo = True
                    break
            time.sleep(0.02)

        terminó_antes_del_cierre = not inscripcion.is_alive()
        soltar.set()
        cierre.join(timeout=self.LIMITE_SEGUNDOS)
        inscripcion.join(timeout=self.LIMITE_SEGUNDOS)
        if cierre.is_alive() or inscripcion.is_alive():
            self.fail(f'un hilo sigue bloqueado después de {self.LIMITE_SEGUNDOS}s (errores: {errores or "ninguno"})')

        self.assertEqual(errores, [])
        self.assertFalse(
            terminó_antes_del_cierre,
            'crear() terminó mientras el periodo se estaba cerrando, sin esperar: '
            'falta el bloqueo del periodo (select_for_update) en InscripcionService.crear',
        )
        self.assertTrue(esperaba_bloqueo, 'crear() no llegó a esperar el bloqueo del periodo')
        self.assertEqual(len(resultados), 1)
        self.assertIsInstance(
            resultados[0], PeriodoNoAbierto,
            f'crear() devolvió {resultados[0]!r} en un periodo que se cerró mientras esperaba: '
            'leyó el estado anterior del periodo. Falta el bloqueo del periodo '
            '(select_for_update) en InscripcionService.crear',
        )
        self.assertFalse(Inscripcion.objects.filter(periodo=self.periodo).exists())


class RepeticionTest(CapacitacionTestBase):
    """T007: repetir el mismo curso en un periodo distinto crea una Inscripcion
    independiente — no altera ni se mezcla con la primera."""

    def setUp(self):
        self.periodo_1 = Periodo.objects.create(
            curso=self.curso_a, nombre='Convocatoria 1', fecha_inicio=date(2026, 1, 1),
        )
        self.periodo_2 = Periodo.objects.create(
            curso=self.curso_a, nombre='Convocatoria 2', fecha_inicio=date(2026, 6, 1),
        )

    def test_segunda_inscripcion_a_periodo_distinto_no_altera_la_primera(self):
        primera = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_1)
        self.assertIsInstance(primera, Inscripcion)
        primera.completado_at = timezone.now()
        primera.save(update_fields=['completado_at'])

        segunda = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_2)
        self.assertIsInstance(segunda, Inscripcion)
        self.assertNotEqual(segunda.pk, primera.pk)
        self.assertIsNone(segunda.completado_at)

        primera.refresh_from_db()
        self.assertIsNotNone(primera.completado_at)
        self.assertEqual(primera.periodo_id, self.periodo_1.id)

        self.assertEqual(
            Inscripcion.objects.filter(colaborador=self.colaborador, curso=self.curso_a).count(), 2,
        )


class InvarianteCursoTest(CapacitacionTestBase):
    """T039: `Inscripcion.curso` es de solo lectura en todo serializer y
    siempre coincide con `periodo.curso` tras crear/actualizar vía
    `InscripcionService` (plan §7, riesgo de divergencia)."""

    def setUp(self):
        self.curso_b = Curso.objects.create(
            titulo='Curso de B', status=self.status_publicado, empresa=self.empresa_a,
        )
        self.periodo_a = Periodo.objects.create(
            curso=self.curso_a, nombre='Convocatoria A', fecha_inicio=date(2026, 1, 1),
            estado=Periodo.Estado.ABIERTO,
        )
        self.inscripcion = InscripcionService.crear(colaborador=self.colaborador, periodo=self.periodo_a)
        self.assertIsInstance(self.inscripcion, Inscripcion)

    def test_curso_queda_copiado_del_periodo_tras_crear(self):
        self.assertEqual(self.inscripcion.curso_id, self.periodo_a.curso_id)

    def test_patch_curso_distinto_al_de_periodo_es_ignorado(self):
        client = APIClient()
        client.force_authenticate(self.colaborador)

        resp = client.patch(
            f'/api/capacitacion/mis-inscripciones/{self.inscripcion.id}/',
            {'curso': self.curso_b.id},
            format='json',
        )
        self.assertIn(resp.status_code, (200, 400))

        self.inscripcion.refresh_from_db()
        self.assertEqual(self.inscripcion.curso_id, self.periodo_a.curso_id)
        self.assertNotEqual(self.inscripcion.curso_id, self.curso_b.id)
