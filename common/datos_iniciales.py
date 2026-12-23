"""Datos mínimos que el sistema necesita para operar.

Los comparten `seed_inicial` (instalación real) y `seed_fake_data` (desarrollo)
para que ambos partan de los mismos catálogos y roles. Nunca se sobrescribe un
registro existente: pudo haberse editado desde la pantalla de Configuración.
"""
from catalogos.models import CatalogStatus, Genero, NivelCompetencia, TipeTema, TipoEvaluacion
from user.models import Role

GENEROS = ["Masculino", "Femenino", "Otro"]

# (nombre, codigo); la posición define `orden`.
ESTADOS = [("Borrador", "borrador"), ("Publicado", "publicado"), ("Archivado", "archivado")]
TIPOS_TEMA = [("Lectura", "lectura"), ("Video", "video"), ("Actividad", "actividad")]
TIPOS_EVALUACION = [("Módulo", "modulo"), ("Final", "final")]
# De menor a mayor dominio: AcreditacionService compara niveles por `orden`.
NIVELES_COMPETENCIA = [
    ("Introduce", "introduce"), ("Refuerza", "refuerza"), ("Desarrolla", "desarrolla"),
    ("Requerida", "requerida"), ("Deseable", "deseable"), ("Complementaria", "complementaria"),
]

# (nombre, nivel_acceso)
ROLES = [("Administrador", 100), ("Capacitador", 50), ("Colaborador", 10)]


def _sembrar_catalogo(model, items):
    return [
        model.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre, "orden": orden})[0]
        for orden, (nombre, codigo) in enumerate(items)
    ]


def sembrar_catalogos():
    return {
        # Genero.nombre no es único: con duplicados, get_or_create fallaría.
        "genero": [
            Genero.objects.filter(nombre=nombre).first() or Genero.objects.create(nombre=nombre)
            for nombre in GENEROS
        ],
        "catalog_status": _sembrar_catalogo(CatalogStatus, ESTADOS),
        "tipo_tema": _sembrar_catalogo(TipeTema, TIPOS_TEMA),
        "tipo_evaluacion": _sembrar_catalogo(TipoEvaluacion, TIPOS_EVALUACION),
        "nivel_competencia": _sembrar_catalogo(NivelCompetencia, NIVELES_COMPETENCIA),
    }


def sembrar_roles():
    return [
        Role.objects.get_or_create(nombre=nombre, defaults={"nivel_acceso": nivel})[0]
        for nombre, nivel in ROLES
    ]
