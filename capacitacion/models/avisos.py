from django.conf import settings
from django.db import models


class EstadoAvisos(models.Model):
    """Hasta cuándo vio el usuario sus avisos (reporte dic 2026, R17).

    Los avisos no se guardan: se calculan de la capacitación en cada consulta
    (AvisosService). Solo se guarda este instante — todo aviso posterior es
    "no leído"."""
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='estado_avisos',
    )
    vistos_hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Estado de avisos'
        verbose_name_plural = 'Estados de avisos'
        default_permissions = ()

    def __str__(self):
        return f'Avisos de {self.usuario} vistos hasta {self.vistos_hasta}'
