"""Avisos automáticos del colaborador (reporte dic 2026, R17).

Se calculan en cada consulta a partir de la capacitación — nadie los redacta:
  - curso disponible: convocatoria abierta de un curso que le corresponde y a
    la que todavía no se inscribió;
  - convocatoria por cerrar: está inscrito, no ha terminado y la convocatoria
    cierra en los próximos DIAS_AVISO_CIERRE días;
  - curso completado;
  - resultado de una evaluación (aprobada o no).
"""
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta

from django.utils import timezone

from capacitacion.models import EstadoAvisos, Inscripcion, Periodo, ResultadoEvaluacion

DIAS_AVISO_CIERRE = 7
DIAS_HISTORIAL = 60
MAXIMO_AVISOS = 30

_MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')


def _fecha_corta(fecha):
    return f'{fecha.day} {_MESES[fecha.month - 1]}'


def _inicio_del_dia(fecha):
    return timezone.make_aware(datetime.combine(fecha, time.min))


@dataclass
class Aviso:
    id: str
    tipo: str
    titulo: str
    mensaje: str
    fecha: datetime
    enlace: str
    leido: bool = False


class AvisosService:
    @staticmethod
    def calcular(usuario, cursos_visibles, ahora=None):
        ahora = ahora or timezone.now()
        hoy = timezone.localdate(ahora)
        desde = ahora - timedelta(days=DIAS_HISTORIAL)
        avisos = []

        inscripciones = list(
            Inscripcion.objects.select_related('curso', 'periodo').filter(colaborador=usuario, activo=True)
        )
        periodos_inscritos = {i.periodo_id for i in inscripciones}

        periodos_abiertos = (
            Periodo.objects.select_related('curso')
            .filter(curso__in=cursos_visibles, estado=Periodo.Estado.ABIERTO, activo=True)
            .exclude(id__in=periodos_inscritos)
            .exclude(fecha_fin__lt=hoy)
        )
        for periodo in periodos_abiertos:
            avisos.append(Aviso(
                id=f'curso-disponible-{periodo.id}',
                tipo='curso_disponible',
                titulo='Curso disponible',
                mensaje=f'Ya puedes inscribirte a «{periodo.curso.titulo}» ({periodo.nombre}).',
                fecha=periodo.creado_at,
                enlace=f'/plataforma/curso/{periodo.curso_id}',
            ))

        for inscripcion in inscripciones:
            periodo = inscripcion.periodo
            if inscripcion.completado_at is None and periodo is not None and periodo.fecha_fin:
                dias = (periodo.fecha_fin - hoy).days
                if 0 <= dias <= DIAS_AVISO_CIERRE:
                    inicio_ventana = _inicio_del_dia(periodo.fecha_fin - timedelta(days=DIAS_AVISO_CIERRE))
                    cuando = 'hoy' if dias == 0 else f'el {_fecha_corta(periodo.fecha_fin)}'
                    avisos.append(Aviso(
                        id=f'convocatoria-por-cerrar-{inscripcion.id}',
                        tipo='convocatoria_por_cerrar',
                        titulo='La convocatoria está por cerrar',
                        mensaje=(
                            f'«{inscripcion.curso.titulo}» cierra {cuando}. '
                            'Termina el curso antes de esa fecha.'
                        ),
                        fecha=max(inscripcion.inscrito_at, inicio_ventana),
                        enlace=f'/plataforma/curso/{inscripcion.curso_id}',
                    ))
            if inscripcion.completado_at and inscripcion.completado_at >= desde:
                avisos.append(Aviso(
                    id=f'curso-completado-{inscripcion.id}',
                    tipo='curso_completado',
                    titulo='Curso completado',
                    mensaje=f'Terminaste «{inscripcion.curso.titulo}». ¡Felicidades!',
                    fecha=inscripcion.completado_at,
                    enlace=f'/plataforma/curso/{inscripcion.curso_id}',
                ))

        resultados = (
            ResultadoEvaluacion.objects.select_related('evaluacion', 'inscripcion__curso')
            .filter(inscripcion__colaborador=usuario, presentado_at__gte=desde, activo=True)
        )
        for resultado in resultados:
            porcentaje = round(100 * resultado.correctas / resultado.total) if resultado.total else 0
            aprobada = porcentaje >= float(resultado.evaluacion.puntaje_minimo)
            avisos.append(Aviso(
                id=f'resultado-evaluacion-{resultado.id}',
                tipo='resultado_evaluacion',
                titulo='Evaluación aprobada' if aprobada else 'Evaluación no aprobada',
                mensaje=(
                    f'Obtuviste {porcentaje}% en «{resultado.evaluacion.titulo}» '
                    f'({resultado.correctas} de {resultado.total}).'
                ),
                fecha=resultado.presentado_at,
                enlace=f'/plataforma/curso/{resultado.inscripcion.curso_id}',
            ))

        avisos.sort(key=lambda a: a.fecha, reverse=True)
        avisos = avisos[:MAXIMO_AVISOS]
        vistos_hasta = (
            EstadoAvisos.objects.filter(usuario=usuario).values_list('vistos_hasta', flat=True).first()
        )
        for aviso in avisos:
            aviso.leido = vistos_hasta is not None and aviso.fecha <= vistos_hasta
        return avisos

    @staticmethod
    def como_dict(avisos):
        return {
            'no_leidos': sum(not a.leido for a in avisos),
            'results': [{**asdict(a), 'fecha': a.fecha.isoformat()} for a in avisos],
        }

    @staticmethod
    def marcar_leidos(usuario, ahora=None):
        EstadoAvisos.objects.update_or_create(
            usuario=usuario, defaults={'vistos_hasta': ahora or timezone.now()},
        )
