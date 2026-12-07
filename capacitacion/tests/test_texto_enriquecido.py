from capacitacion.models import ContenidoBloque, ContenidoBloqueItem
from capacitacion.tests.base import CapacitacionTestBase


class TextoEnriquecidoSeGuardaSanitizadoTests(CapacitacionTestBase):
    """El `texto` de bloques/items acepta HTML enriquecido (negritas, resaltado,
    tipos de letra) pero se sanitiza AL GUARDAR, no solo al mostrar — si no, un
    payload malicioso quedaría persistido y se ejecutaría para cada colaborador
    que vea el tema (stored XSS vía dangerouslySetInnerHTML en el frontend)."""

    def test_bloque_conserva_negritas_y_links_permitidos(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1,
            texto='<b>importante</b> <a href="https://ejemplo.com" rel="noopener noreferrer" target="_blank">ver</a>',
        )
        self.assertIn('<b>importante</b>', bloque.texto)
        self.assertIn('href="https://ejemplo.com"', bloque.texto)

    def test_bloque_elimina_script_al_guardar(self):
        bloque = ContenidoBloque.objects.create(
            tema=self.tema_a, tipo=self.tipo_texto, orden=1,
            texto='<p>hola</p><script>alert(document.cookie)</script>',
        )
        self.assertNotIn('<script', bloque.texto)

    def test_item_de_bloque_tambien_se_sanitiza(self):
        bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_texto, orden=1)
        item = ContenidoBloqueItem.objects.create(
            bloque=bloque, orden=1, texto='<img src=x onerror="alert(1)"><i>cursiva</i>',
        )
        self.assertNotIn('onerror', item.texto)
        self.assertIn('<i>cursiva</i>', item.texto)

    def test_titulo_de_item_tambien_se_sanitiza(self):
        bloque = ContenidoBloque.objects.create(tema=self.tema_a, tipo=self.tipo_texto, orden=1)
        item = ContenidoBloqueItem.objects.create(
            bloque=bloque, orden=1, titulo='<b>SEO</b><script>alert(1)</script>',
        )
        self.assertIn('<b>SEO</b>', item.titulo)
        self.assertNotIn('<script', item.titulo)
