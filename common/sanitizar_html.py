import bleach

# Allowlist pactada con el frontend (negritas/cursiva/subrayado, listas y
# links) para `texto`/`titulo` de ContenidoBloque/ContenidoBloqueItem. Se
# sanitiza al GUARDAR, no solo al mostrar: el frontend renderiza este HTML
# directo via dangerouslySetInnerHTML, asi que un payload sin sanitizar
# quedaria guardado y se ejecutaria en el navegador de cada colaborador que
# vea ese tema. Mantener esta lista en sync con docs/CONTRATO_BLOQUES_FRONTEND.md.
_TAGS_PERMITIDOS = ['b', 'strong', 'i', 'em', 'u', 'a', 'ul', 'li', 'br']
_ATRIBUTOS_PERMITIDOS = {'a': ['href', 'rel', 'target']}
_PROTOCOLOS_PERMITIDOS = ['http', 'https', 'mailto']


def sanitizar_texto_enriquecido(html):
    if not html:
        return html
    return bleach.clean(
        html,
        tags=_TAGS_PERMITIDOS,
        attributes=_ATRIBUTOS_PERMITIDOS,
        protocols=_PROTOCOLOS_PERMITIDOS,
        strip=True,
    )
