"""Medidas de referencia de las imágenes de contenido (reporte dic 2026, R14).

Por tipo de bloque: proporción, medida recomendada en píxeles y peso máximo
del archivo. El editor las muestra junto a cada carga y la API rechaza un
archivo más pesado o en otro formato. Mantener en sync con
app/components/dash/capacitacion/bloques/medidas-imagen.ts (frontend).
"""
from PIL import Image

MB = 1024 * 1024

# codigo de tipo de bloque -> medida. Para los ítems (tarjetas, paneles,
# diapositivas) se usa el tipo del bloque al que pertenecen.
MEDIDAS = {
    'texto-imagen': {'nombre': 'Texto con imagen', 'proporcion': '16:9', 'ancho': 1600, 'alto': 900, 'peso_max': 2 * MB},
    'texto-elemento-dinamico': {
        'nombre': 'Texto con elemento dinámico', 'proporcion': '16:9', 'ancho': 1600, 'alto': 900, 'peso_max': 2 * MB,
    },
    'solo-imagen': {'nombre': 'Solo imagen', 'proporcion': '16:9', 'ancho': 1920, 'alto': 1080, 'peso_max': 3 * MB},
    'texto-presentacion': {'nombre': 'Diapositiva', 'proporcion': '16:9', 'ancho': 1600, 'alto': 900, 'peso_max': 2 * MB},
    'texto-presentacion-paneles': {
        'nombre': 'Diapositiva', 'proporcion': '16:9', 'ancho': 1600, 'alto': 900, 'peso_max': 2 * MB,
    },
    # Formato compacto, con el texto al lado (reporte, apartado 4, opción B).
    'texto-paneles': {'nombre': 'Panel', 'proporcion': '4:3', 'ancho': 1280, 'alto': 960, 'peso_max': int(1.5 * MB)},
    'texto-tarjetas': {'nombre': 'Tarjeta', 'proporcion': '4:3', 'ancho': 800, 'alto': 600, 'peso_max': 1 * MB},
}
MEDIDA_POR_DEFECTO = {'nombre': 'Imagen', 'proporcion': '16:9', 'ancho': 1600, 'alto': 900, 'peso_max': 2 * MB}
FORMATOS_PERMITIDOS = {'JPEG', 'PNG', 'WEBP'}


def medida_para(tipo_codigo):
    return MEDIDAS.get((tipo_codigo or '').strip().lower(), MEDIDA_POR_DEFECTO)


def _mb(bytes_):
    valor = bytes_ / MB
    return f'{valor:.1f}'.rstrip('0').rstrip('.') + ' MB'


def recomendacion(medida):
    return (
        f'Recomendado: {medida["ancho"]} × {medida["alto"]} px ({medida["proporcion"]}), '
        f'JPG, PNG o WebP, máximo {_mb(medida["peso_max"])}.'
    )


def _formato(archivo):
    imagen = getattr(archivo, 'image', None)  # lo deja el ImageField al validar
    if imagen is not None and getattr(imagen, 'format', None):
        return imagen.format
    try:
        posicion = archivo.tell()
        archivo.seek(0)
        with Image.open(archivo) as im:
            formato = im.format
        archivo.seek(posicion)
        return formato
    except Exception:
        return None


def error_de_imagen(archivo, tipo_codigo):
    """Mensaje de error si el archivo no cumple la medida de su tipo, o None."""
    if not archivo:
        return None
    medida = medida_para(tipo_codigo)
    if _formato(archivo) not in FORMATOS_PERMITIDOS:
        return f'Formato no permitido. {recomendacion(medida)}'
    if archivo.size > medida['peso_max']:
        return (
            f'La imagen pesa {_mb(archivo.size)} y el máximo para «{medida["nombre"]}» es '
            f'{_mb(medida["peso_max"])}. {recomendacion(medida)}'
        )
    return None
