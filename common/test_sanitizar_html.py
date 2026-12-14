from django.test import SimpleTestCase

from common.sanitizar_html import sanitizar_texto_enriquecido


class SanitizarTextoEnriquecidoTests(SimpleTestCase):
    """El texto enriquecido (negritas, listas, links) de los bloques se guarda
    como HTML — si no se sanitiza, un payload malicioso guardado una vez se
    ejecutaría en el navegador de cada colaborador que vea ese tema (stored
    XSS vía dangerouslySetInnerHTML en el frontend). Allowlist pactada con el
    frontend: p, b, strong, i, em, u, a, ul, ol, li, br; en <a> solo href/rel/target."""

    def test_permite_parrafos_sin_atributos(self):
        """El editor guarda un <p> por párrafo; quitarlo pega todo en una línea."""
        self.assertEqual(sanitizar_texto_enriquecido('<p>uno</p><p>dos</p>'), '<p>uno</p><p>dos</p>')
        self.assertEqual(sanitizar_texto_enriquecido('<p style="color:red" onclick="x()">a</p>'), '<p>a</p>')

    def test_permite_lista_numerada(self):
        html = '<ol><li>uno</li><li>dos</li></ol>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_permite_negritas_cursivas_subrayado(self):
        html = '<b>negrita</b> <strong>fuerte</strong> <i>cursiva</i> <em>enfasis</em> <u>subrayado</u>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_permite_listas_y_salto_de_linea(self):
        html = '<ul><li>uno</li><li>dos</li></ul><br>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_permite_link_con_href_rel_target(self):
        html = '<a href="https://ejemplo.com" rel="noopener noreferrer" target="_blank">ver</a>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_permite_mailto(self):
        html = '<a href="mailto:alguien@ejemplo.com">escribir</a>'
        self.assertEqual(sanitizar_texto_enriquecido(html), html)

    def test_elimina_href_javascript(self):
        html = '<a href="javascript:alert(1)">click</a>'
        resultado = sanitizar_texto_enriquecido(html)
        self.assertNotIn('javascript:', resultado)

    def test_elimina_script_y_su_contenido_no_se_ejecuta(self):
        html = '<p>hola</p><script>alert(1)</script>'
        resultado = sanitizar_texto_enriquecido(html)
        self.assertNotIn('<script', resultado)

    def test_elimina_atributo_onerror(self):
        html = '<img src="x.png" onerror="alert(1)">'
        resultado = sanitizar_texto_enriquecido(html)
        self.assertNotIn('onerror', resultado)

    def test_elimina_tags_fuera_de_la_allowlist(self):
        html = '<span style="color:red">texto</span><mark>resaltado</mark><div>bloque</div>'
        resultado = sanitizar_texto_enriquecido(html)
        self.assertNotIn('<span', resultado)
        self.assertNotIn('<mark', resultado)
        self.assertNotIn('<div', resultado)

    def test_elimina_class_y_otros_atributos_en_a(self):
        html = '<a href="https://ejemplo.com" class="link" onclick="algo()">ver</a>'
        resultado = sanitizar_texto_enriquecido(html)
        self.assertNotIn('class', resultado)
        self.assertNotIn('onclick', resultado)

    def test_cadena_vacia_se_queda_vacia(self):
        self.assertEqual(sanitizar_texto_enriquecido(''), '')

    def test_texto_plano_sin_marcado_no_cambia(self):
        self.assertEqual(sanitizar_texto_enriquecido('texto plano sin html'), 'texto plano sin html')
