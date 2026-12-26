from django.db import transaction
from django.utils.html import strip_tags
from rest_framework import serializers
from capacitacion.medidas_imagen import error_de_imagen
from capacitacion.models import (
    Curso, Periodo, Modulo, Tema,
    ContenidoBloque, ContenidoBloqueItem, ContenidoBloqueArchivo, ContenidoBloqueOpcion,
)
from common.serializers import ArchivoProtegidoField, ImagenProtegidaField


def url_stream_video(bloque, context):
    """URL reproducible del MP4 subido (VideoStreamView valida el JWT). La usan
    tanto el editor (vista previa) como el colaborador."""
    if not bloque.video_archivo:
        return None
    request = context.get('request')
    if request is None:
        return None
    return request.build_absolute_uri(f'/api/capacitacion/stream/{bloque.pk}/')


class CursoSerializer(serializers.ModelSerializer):
    status_nombre = serializers.CharField(source='status.nombre', read_only=True)
    imagen = ImagenProtegidaField(required=False, allow_null=True)
    banner = ImagenProtegidaField(required=False, allow_null=True)

    class Meta:
        model = Curso
        fields = (
            'id', 'titulo', 'descripcion', 'duracion_horas',
            'imagen', 'banner', 'status', 'status_nombre',
            'empresa', 'creado_por',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('creado_por', 'creado_at', 'actualizado_at')


class PeriodoSerializer(serializers.ModelSerializer):
    curso_titulo = serializers.CharField(source='curso.titulo', read_only=True)
    total_inscritos = serializers.SerializerMethodField()

    class Meta:
        model = Periodo
        fields = (
            'id', 'curso', 'curso_titulo', 'nombre',
            'fecha_inicio', 'fecha_fin', 'estado', 'total_inscritos',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('creado_at', 'actualizado_at')

    def get_total_inscritos(self, obj):
        anotado = getattr(obj, 'total_inscritos', None)
        return anotado if anotado is not None else obj.inscripciones.count()

    def validate_curso(self, curso):
        # Las inscripciones del periodo guardan también `curso`: moverlo de curso
        # las dejaría inconsistentes.
        if self.instance is not None and curso != self.instance.curso:
            raise serializers.ValidationError('No se puede cambiar el curso de un periodo existente.')
        return curso

    def validate(self, attrs):
        inicio = attrs.get('fecha_inicio', getattr(self.instance, 'fecha_inicio', None))
        fin = attrs.get('fecha_fin', getattr(self.instance, 'fecha_fin', None))
        if inicio and fin and fin < inicio:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha de fin no puede ser anterior a la fecha de inicio.'}
            )
        return attrs


class ModuloSerializer(serializers.ModelSerializer):
    class Meta:
        model = Modulo
        fields = (
            'id', 'curso', 'titulo', 'descripcion', 'orden',
            'horas_teoricas', 'horas_practicas', 'tiene_evaluacion',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('creado_at', 'actualizado_at')


class TemaSerializer(serializers.ModelSerializer):
    tipo_nombre = serializers.CharField(source='tipo.nombre', read_only=True)

    class Meta:
        model = Tema
        fields = (
            'id', 'modulo', 'titulo', 'duracion_estimada',
            'tipo', 'tipo_nombre', 'orden',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('creado_at', 'actualizado_at')


CAMPOS_PIE_DE_IMAGEN = ('imagen_descripcion', 'imagen_fuente', 'imagen_fecha')
MENSAJE_PIE_FALTANTE = 'Toda imagen necesita un pie de imagen: escribe al menos la descripción.'
# Segunda imagen (reverso) de una tarjeta — R07.
CAMPOS_IMAGEN_REVERSO = ('imagen_reverso_url', 'imagen_reverso_archivo')
CAMPOS_PIE_DE_IMAGEN_REVERSO = ('imagen_reverso_descripcion', 'imagen_reverso_fuente', 'imagen_reverso_fecha')
TIPO_VERDADERO_FALSO = 'verdadero-falso'
OPCIONES_VERDADERO_FALSO = ('Verdadero', 'Falso')

MENSAJE_PIE_REVERSO_FALTANTE = (
    'La segunda imagen de la tarjeta también necesita su pie: escribe al menos la descripción.'
)


class PieDeImagenMixin:
    """Toda imagen de contenido (bloque o ítem) debe llevar un pie de imagen:
    descripción obligatoria, y fuente y fecha/periodo opcionales (texto
    libre, p. ej. "marzo 2025"). El colaborador lo ve bajo la imagen y la
    descripción es también su texto alternativo.

    Se valida contra el estado FINAL (lo guardado + lo que llega en la
    petición): un PATCH que solo cambia el texto de un bloque que ya tiene
    imagen sin descripción también se rechaza, para que ninguna imagen quede
    sin referenciar."""

    def _validar_pie_de_imagen(self, attrs, prefijo='imagen', mensaje=MENSAJE_PIE_FALTANTE):
        campos_pie = (f'{prefijo}_descripcion', f'{prefijo}_fuente', f'{prefijo}_fecha')
        for campo in campos_pie:
            if isinstance(attrs.get(campo), str):
                attrs[campo] = strip_tags(attrs[campo]).strip()

        def final(campo):
            if campo in attrs:
                return attrs[campo]
            return getattr(self.instance, campo, None) if self.instance is not None else None

        tiene_imagen = bool(final(f'{prefijo}_url')) or bool(final(f'{prefijo}_archivo'))
        if tiene_imagen and not (final(f'{prefijo}_descripcion') or '').strip():
            raise serializers.ValidationError({f'{prefijo}_descripcion': [mensaje]})
        return attrs


def _validar_medida(attrs, campos, tipo_codigo):
    """R14: formato y peso máximo de cada imagen subida, según su tipo de bloque."""
    errores = {}
    for campo in campos:
        mensaje = error_de_imagen(attrs.get(campo), tipo_codigo)
        if mensaje:
            errores[campo] = [mensaje]
    if errores:
        raise serializers.ValidationError(errores)


class ContenidoBloqueItemSerializer(PieDeImagenMixin, serializers.ModelSerializer):
    imagen_archivo = ImagenProtegidaField(required=False, allow_null=True)
    imagen_reverso_archivo = ImagenProtegidaField(required=False, allow_null=True)

    class Meta:
        model = ContenidoBloqueItem
        fields = (
            'id', 'bloque', 'orden', 'titulo', 'texto',
            'imagen_url', 'imagen_archivo', *CAMPOS_PIE_DE_IMAGEN,
            *CAMPOS_IMAGEN_REVERSO, *CAMPOS_PIE_DE_IMAGEN_REVERSO, 'items',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('activo', 'creado_at', 'actualizado_at')

    def validate(self, attrs):
        bloque = attrs.get('bloque') or getattr(self.instance, 'bloque', None)
        _validar_medida(
            attrs, ('imagen_archivo', 'imagen_reverso_archivo'),
            bloque.tipo.codigo if bloque is not None else None,
        )
        attrs = self._validar_pie_de_imagen(super().validate(attrs))
        return self._validar_pie_de_imagen(
            attrs, prefijo='imagen_reverso', mensaje=MENSAJE_PIE_REVERSO_FALTANTE,
        )


class ContenidoBloqueArchivoSerializer(serializers.ModelSerializer):
    file = ArchivoProtegidoField()

    class Meta:
        model = ContenidoBloqueArchivo
        # Nota: ContenidoBloqueArchivo hereda de BaseFileEntity -> Base (created_at/status),
        # NO de BaseModel (creado_at/activo) como el resto de capacitacion.models.
        fields = (
            'id', 'bloque', 'orden', 'file', 'original_name', 'mime_type',
            'size', 'size_formatted', 'file_type', 'description', 'checksum',
            'status', 'created_at',
        )
        read_only_fields = (
            'original_name', 'mime_type', 'size', 'size_formatted',
            'file_type', 'checksum', 'created_at',
        )


class ContenidoBloqueOpcionSerializer(serializers.ModelSerializer):
    """Autoría de opciones para bloques 'opcion-multiple'/'verdadero-falso'.
    Incluye `es_correcta` — SOLO para el admin, nunca para el colaborador
    (ver ContenidoBloqueOpcionColaboradorSerializer en serializers/colaborador.py)."""

    class Meta:
        model = ContenidoBloqueOpcion
        fields = (
            'id', 'bloque', 'orden', 'texto', 'es_correcta',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('activo', 'creado_at', 'actualizado_at')


class ContenidoBloqueSerializer(PieDeImagenMixin, serializers.ModelSerializer):
    tipo_nombre = serializers.CharField(source='tipo.nombre', read_only=True)
    tipo_codigo = serializers.CharField(source='tipo.codigo', read_only=True)
    bloque_items = ContenidoBloqueItemSerializer(many=True, read_only=True)
    archivos = ContenidoBloqueArchivoSerializer(many=True, read_only=True)
    opciones = ContenidoBloqueOpcionSerializer(many=True, read_only=True)
    video_archivo = ArchivoProtegidoField(required=False, allow_null=True)
    # Sin esto el editor no tiene cómo reproducir un MP4 subido: la vista previa
    # quedaba vacía y parecía que el video "desaparecía" (reporte dic 2026, R09/R10).
    video_stream_url = serializers.SerializerMethodField()
    imagen_archivo = ImagenProtegidaField(required=False, allow_null=True)
    # "Verdadero o falso" (R16): el editor manda cuál es la respuesta correcta
    # y el servidor marca la opción correspondiente — así nunca quedan dos
    # opciones correctas ni ninguna. Se devuelve calculada de las opciones.
    respuesta_verdadero = serializers.BooleanField(required=False, allow_null=True, write_only=True)

    class Meta:
        model = ContenidoBloque
        fields = (
            'id', 'tema', 'tipo', 'tipo_nombre', 'tipo_codigo', 'orden',
            'texto', 'variante', 'items', 'filas',
            'video_url', 'video_archivo', 'video_stream_url',
            'imagen_url', 'imagen_archivo',
            *CAMPOS_PIE_DE_IMAGEN, 'orientacion_imagen',
            'embed_url', 'explicacion', 'respuesta_verdadero',
            'bloque_items', 'archivos', 'opciones',
            'activo', 'creado_at', 'actualizado_at',
        )
        read_only_fields = ('activo', 'creado_at', 'actualizado_at')

    def validate(self, attrs):
        tipo = attrs.get('tipo') or getattr(self.instance, 'tipo', None)
        _validar_medida(attrs, ('imagen_archivo',), tipo.codigo if tipo is not None else None)
        if isinstance(attrs.get('explicacion'), str):
            attrs['explicacion'] = strip_tags(attrs['explicacion']).strip()
        return self._validar_pie_de_imagen(super().validate(attrs))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.tipo.codigo == TIPO_VERDADERO_FALSO:
            correcta = next((o for o in instance.opciones.all() if o.es_correcta), None)
            data['respuesta_verdadero'] = None if correcta is None else correcta.texto == 'Verdadero'
        else:
            data['respuesta_verdadero'] = None
        return data

    @staticmethod
    def _aplicar_verdadero_falso(bloque, respuesta):
        if bloque.tipo.codigo != TIPO_VERDADERO_FALSO:
            return
        for orden, texto in enumerate(OPCIONES_VERDADERO_FALSO, start=1):
            ContenidoBloqueOpcion.objects.get_or_create(bloque=bloque, texto=texto, defaults={'orden': orden})
        if respuesta is not None:
            correcta = 'Verdadero' if respuesta else 'Falso'
            for opcion in bloque.opciones.all():
                debe = opcion.texto == correcta
                if opcion.es_correcta != debe:
                    opcion.es_correcta = debe
                    opcion.save(update_fields=['es_correcta'])

    def create(self, validated_data):
        respuesta = validated_data.pop('respuesta_verdadero', None)
        with transaction.atomic():
            bloque = super().create(validated_data)
            self._aplicar_verdadero_falso(bloque, respuesta)
        return bloque

    def update(self, instance, validated_data):
        respuesta = validated_data.pop('respuesta_verdadero', None)
        with transaction.atomic():
            bloque = super().update(instance, validated_data)
            self._aplicar_verdadero_falso(bloque, respuesta)
        return bloque

    def get_video_stream_url(self, obj):
        return url_stream_video(obj, self.context)
