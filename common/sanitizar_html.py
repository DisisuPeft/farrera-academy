import re

import bleach
from bleach.css_sanitizer import CSSSanitizer

# Allowlist pactada con el frontend (párrafos, negritas/cursiva/subrayado,
# listas y links) para `texto`/`titulo` de ContenidoBloque/ContenidoBloqueItem.
# `p` es obligatorio: el editor (TipTap) guarda un <p> por párrafo, y si se
# elimina bleach lo reemplaza por un '\n' que el navegador colapsa a un espacio
# — todos los párrafos quedaban en una sola línea (reporte dic 2026, R01–R07). Se
# sanitiza al GUARDAR, no solo al mostrar: el frontend renderiza este HTML
# directo via dangerouslySetInnerHTML, asi que un payload sin sanitizar
# quedaria guardado y se ejecutaria en el navegador de cada colaborador que
# vea ese tema. Mantener esta lista en sync con docs/CONTRATO_BLOQUES_FRONTEND.md.
_TAGS_PERMITIDOS = [
    'p',
    'b',
    'strong',
    'i',
    'em',
    'u',
    'a',
    'ul',
    'ol',
    'li',
    'br',
    'span',
]
# Alineación de párrafos (reporte dic 2026, R08): el editor la guarda como
# clase del <p>. Solo se aceptan estos dos valores exactos — nunca una clase
# libre, que permitiría inyectar estilos arbitrarios (p. ej. "fixed inset-0").
CLASES_DE_ALINEACION = ('text-center', 'text-justify')
TAMANOS_FUENTE_PERMITIDOS = (
    '14px',
    '16px',
    '20px',
    '24px',
    '28px',
    '32px',
)

CSS_PERMITIDO = CSSSanitizer(
    allowed_css_properties=['font-size']
)


def _atributo_de_parrafo_permitido(tag, nombre, valor):
    return nombre == 'class' and valor in CLASES_DE_ALINEACION

def _atributo_de_span_permitido(tag, nombre, valor):
    if nombre != 'style':
        return False

    match = re.fullmatch(
        r'\s*font-size\s*:\s*(14|16|20|24|28|32)px\s*;?\s*',
        valor,
    )

    if not match:
        return False

    tamano = f'{match.group(1)}px'

    return tamano in TAMANOS_FUENTE_PERMITIDOS
_ATRIBUTOS_PERMITIDOS = {
    'a': ['href', 'rel', 'target'],
    'p': _atributo_de_parrafo_permitido,
    'span': _atributo_de_span_permitido,
}
_PROTOCOLOS_PERMITIDOS = ['http', 'https', 'mailto']


def sanitizar_texto_enriquecido(html):
    if not html:
        return html

    return bleach.clean(
        html,
        tags=_TAGS_PERMITIDOS,
        attributes=_ATRIBUTOS_PERMITIDOS,
        protocols=_PROTOCOLOS_PERMITIDOS,
        css_sanitizer=CSS_PERMITIDO,
        strip=True,
    )
