import random
import string
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from faker import Faker

from catalogos.models import (
    Genero,
    EstadoPais,
    Localidad,
    CatalogStatus,
    TipoBloqueContenido,
    TipeTema,
    TipoEvaluacion,
    NivelCompetencia,
)
from common.datos_iniciales import sembrar_catalogos, sembrar_roles
from sistema.models import Empresa, Dependencia, Departamento, Puesto
from user.models import UserCustomize, Role
from capacitacion.models.curso import (
    Curso, Periodo, Modulo as ModuloCurso, Tema, ContenidoBloque, ContenidoBloqueRespuesta,
)
from capacitacion.models.evaluacion import Evaluacion, Pregunta, OpcionPregunta
from capacitacion.models.progreso import Inscripcion, ProgresoTema, ResultadoEvaluacion
from capacitacion.services.finalizacion_service import FinalizacionService
from capacitacion.services.inscripcion_service import InscripcionService
from competencias.models.competencia import Competencia, CompetenciaCurso, CompetenciaPuesto
from competencias.models.colaborador import CompetenciaColaborador
from competencias.models.ruta import RutaAprendizaje, RutaAprendizajeCurso

fake = Faker("es_MX")


def rand_digits(n):
    return "".join(random.choices(string.digits, k=n))


def rand_letters(n):
    return "".join(random.choices(string.ascii_uppercase, k=n))


def unique_curp(seen):
    while True:
        value = (rand_letters(4) + rand_digits(6) + rand_letters(6) + rand_digits(2))[:18]
        if value not in seen:
            seen.add(value)
            return value


def unique_rfc(seen):
    while True:
        value = (rand_letters(4) + rand_digits(6) + rand_letters(3))[:13]
        if value not in seen:
            seen.add(value)
            return value


class Command(BaseCommand):
    help = (
        "SOLO DESARROLLO: puebla la base con datos falsos y un superusuario de contraseña "
        "conocida. Para una instalación real usa seed_inicial."
    )

    def add_arguments(self, parser):
        parser.add_argument("--flush", action="store_true", help="Borra los datos previos de los modelos poblados antes de generar nuevos.")
        parser.add_argument("--forzar", action="store_true", help="Permite ejecutarlo con DEBUG=False.")

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["forzar"]:
            raise CommandError(
                "seed_fake_data es solo para desarrollo y DEBUG está desactivado. "
                "Usa seed_inicial, o --forzar si de verdad quieres datos falsos aquí."
            )

        with transaction.atomic():
            # Dentro de la transacción: si la generación falla, el borrado se revierte.
            if options["flush"]:
                self.flush_data()

            catalogos = self.seed_catalogos()
            empresa, dependencias = self.seed_sistema()
            departamentos, puestos = self.seed_organizacion()
            self.stdout.write("Roles y navegación...")
            roles = sembrar_roles()
            call_command("seed_navegacion", stdout=self.stdout)
            usuarios = self.seed_usuarios(catalogos, dependencias, puestos, roles)
            self.seed_superusuario(dependencias)
            competencias = self.seed_competencias()
            cursos = self.seed_cursos(catalogos)
            self.seed_competencia_curso(competencias, cursos, catalogos["nivel_competencia"])
            self.seed_competencia_puesto(competencias, puestos, catalogos["nivel_competencia"])
            self.seed_rutas(competencias, cursos, catalogos["nivel_competencia"])
            self.seed_evaluaciones(cursos, catalogos["tipo_evaluacion"])
            periodos = self.seed_periodos(cursos)
            self.seed_progreso(usuarios, periodos)

        self.stdout.write(self.style.SUCCESS("Datos falsos generados correctamente."))

    # ------------------------------------------------------------------
    def flush_data(self):
        self.stdout.write("Eliminando datos previos...")
        models_in_order = [
            ContenidoBloqueRespuesta, ResultadoEvaluacion, ProgresoTema,
            CompetenciaColaborador, Inscripcion, Periodo, RutaAprendizajeCurso, RutaAprendizaje,
            CompetenciaPuesto, CompetenciaCurso, Competencia,
            OpcionPregunta, Pregunta, Evaluacion,
            ContenidoBloque, Tema, ModuloCurso, Curso,
            Puesto, Departamento,
            UserCustomize, Role,
            Dependencia, Empresa,
            NivelCompetencia, TipoEvaluacion, TipeTema, TipoBloqueContenido, CatalogStatus,
            Localidad, EstadoPais, Genero,
        ]
        for model in models_in_order:
            model.objects.all().delete()

    # ------------------------------------------------------------------
    def seed_catalogos(self):
        self.stdout.write("Catálogos...")
        catalogos = sembrar_catalogos()

        paises_data = [
            ("Ciudad de México", [("Benito Juárez", "BJ"), ("Coyoacán", "COY"), ("Tlalpan", "TLP")]),
            ("Jalisco", [("Guadalajara", "GDL"), ("Zapopan", "ZAP")]),
            ("Nuevo León", [("Monterrey", "MTY"), ("San Pedro", "SPGG")]),
        ]
        localidades = []
        for nombre_estado, ciudades in paises_data:
            estado, _ = EstadoPais.objects.get_or_create(name=nombre_estado)
            for nombre_ciudad, clave in ciudades:
                loc, _ = Localidad.objects.get_or_create(country=estado, name=nombre_ciudad, clave=clave)
                localidades.append(loc)

        call_command("seed_tipos_bloque", stdout=self.stdout)
        # Solo los tipos para los que seed_cursos sabe generar contenido.
        catalogos["tipo_bloque"] = list(TipoBloqueContenido.objects.filter(codigo__in=[
            "texto-imagen", "texto-video", "texto-elemento-dinamico", "texto-presentacion-paneles",
            "texto-presentacion", "texto-paneles", "texto-tarjetas",
        ]))
        catalogos["localidad"] = localidades
        return catalogos

    # ------------------------------------------------------------------
    def seed_sistema(self):
        self.stdout.write("Empresa y dependencias...")
        empresa, _ = Empresa.objects.get_or_create(
            # Por slug (es el único): seed_inicial pudo haberla creado ya.
            slug="farrera-academy",
            defaults={
                "razon_social": "Farrera Academy S.A. de C.V.",
                "sitio_web": "https://farrera-academy.example.com",
                "telefono": "5555555555",
                "email_contacto": "contacto@farrera-academy.example.com",
                "direccion": fake.address(),
                "rfc": "FAR920101ABC",
            },
        )
        nombres_dependencia = ["Dirección General", "Recursos Humanos", "Tecnología", "Operaciones"]
        dependencias = []
        for nombre in nombres_dependencia:
            dep, _ = Dependencia.objects.get_or_create(
                nombre=nombre,
                empresa=empresa,
                defaults={
                    "telefono": fake.phone_number()[:20],
                    "email_contacto": fake.company_email(),
                    "direccion": fake.address(),
                },
            )
            dependencias.append(dep)
        return empresa, dependencias

    # ------------------------------------------------------------------
    def seed_organizacion(self):
        self.stdout.write("Departamentos y puestos...")
        departamentos_data = {
            "Recursos Humanos": ["Reclutador", "Generalista de RH", "Jefe de RH"],
            "Tecnología": ["Desarrollador", "QA", "Líder Técnico"],
            "Capacitación": ["Instructor", "Coordinador de Capacitación"],
            "Operaciones": ["Analista de Operaciones", "Supervisor"],
        }
        departamentos = []
        puestos = []
        for nombre_depto, puestos_nombres in departamentos_data.items():
            depto, _ = Departamento.objects.get_or_create(
                nombre=nombre_depto,
                codigo=fake.unique.slug(),
                defaults={"descripcion": fake.sentence()},
            )
            departamentos.append(depto)
            for nombre_puesto in puestos_nombres:
                puesto, _ = Puesto.objects.get_or_create(
                    departamento=depto,
                    codigo=fake.unique.slug(),
                    defaults={"nombre": nombre_puesto, "descripcion": fake.sentence()},
                )
                puestos.append(puesto)
        return departamentos, puestos

    # ------------------------------------------------------------------
    def seed_usuarios(self, catalogos, dependencias, puestos, roles, cantidad=25):
        self.stdout.write("Usuarios colaboradores...")
        curps_usadas = set(UserCustomize.objects.values_list("curp", flat=True))
        rfcs_usados = set(UserCustomize.objects.values_list("rfc", flat=True))
        num_colabs_usados = set(UserCustomize.objects.values_list("num_colab", flat=True))

        usuarios = []
        for _ in range(cantidad):
            num_colab = int(rand_digits(5))
            while num_colab in num_colabs_usados:
                num_colab = int(rand_digits(5))
            num_colabs_usados.add(num_colab)

            nombre = fake.first_name()
            apellido_paterno = fake.last_name()
            apellido_materno = fake.last_name()
            email = f"{nombre}.{apellido_paterno}.{num_colab}@farrera-academy.example.com".lower()

            usuario = UserCustomize.objects.create_user(
                email=email,
                password="colaborador123",
                num_colab=num_colab,
                nombre=nombre,
                apellido_paterno=apellido_paterno,
                apellido_materno=apellido_materno,
                genero=random.choice(catalogos["genero"]),
                fecha_nacimiento=fake.date_of_birth(minimum_age=18, maximum_age=60),
                telefono=fake.phone_number()[:15],
                puesto=random.choice(puestos),
                curp=unique_curp(curps_usadas),
                rfc=unique_rfc(rfcs_usados),
                fecha_alta=fake.date_between(start_date="-5y", end_date="today"),
                dependencia=random.choice(dependencias),
            )
            usuario.roles.add(random.choice(roles))
            usuarios.append(usuario)
        return usuarios

    # ------------------------------------------------------------------
    def seed_superusuario(self, dependencias):
        num_colab = 15947
        if UserCustomize.objects.filter(num_colab=num_colab).exists():
            self.stdout.write(self.style.WARNING(f"El usuario con num_colab={num_colab} ya existe, se omite."))
            return

        self.stdout.write(f"Creando superusuario num_colab={num_colab}...")
        curps_usadas = set(UserCustomize.objects.values_list("curp", flat=True))
        rfcs_usados = set(UserCustomize.objects.values_list("rfc", flat=True))

        UserCustomize.objects.create_superuser(
            email="daniel.superuser@farrera-academy.example.com",
            password="daniel123",
            num_colab=num_colab,
            nombre="Daniel",
            apellido_paterno="Superusuario",
            apellido_materno="",
            curp=unique_curp(curps_usadas),
            rfc=unique_rfc(rfcs_usados),
            fecha_alta=timezone.now().date(),
            dependencia=dependencias[0],
        )

    # ------------------------------------------------------------------
    def seed_competencias(self, cantidad=8):
        self.stdout.write("Competencias...")
        nombres = [
            "Comunicación efectiva", "Trabajo en equipo", "Liderazgo", "Resolución de problemas",
            "Atención al cliente", "Manejo de Excel", "Programación en Python", "Gestión del tiempo",
        ][:cantidad]
        competencias = []
        for nombre in nombres:
            comp, _ = Competencia.objects.get_or_create(
                codigo=fake.unique.slug(),
                defaults={
                    "nombre": nombre,
                    "descripcion": fake.sentence(),
                    "icono": "star",
                    "color": fake.hex_color(),
                },
            )
            competencias.append(comp)
        return competencias

    # ------------------------------------------------------------------
    def seed_cursos(self, catalogos, cantidad=6):
        self.stdout.write("Cursos, módulos, temas y bloques...")
        titulos = [
            "Inducción a la empresa", "Seguridad e higiene", "Atención al cliente",
            "Excel intermedio", "Liderazgo de equipos", "Introducción a Python",
        ][:cantidad]
        cursos = []
        for titulo in titulos:
            curso = Curso.objects.create(
                titulo=titulo,
                descripcion=fake.paragraph(nb_sentences=5),
                duracion_horas=random.choice([4, 8, 12, 20]),
                status=random.choice(catalogos["catalog_status"]),
            )
            cursos.append(curso)

            for m_orden in range(1, random.randint(2, 4)):
                modulo = ModuloCurso.objects.create(
                    curso=curso,
                    titulo=f"Módulo {m_orden}: {fake.sentence(nb_words=4)}",
                    descripcion=fake.sentence(),
                    orden=m_orden,
                    horas_teoricas=random.choice([1, 2, 3]),
                    horas_practicas=random.choice([0, 1, 2]),
                    tiene_evaluacion=True,
                )
                for t_orden in range(1, random.randint(2, 4)):
                    tema = Tema.objects.create(
                        modulo=modulo,
                        titulo=fake.sentence(nb_words=5),
                        duracion_estimada=f"{random.randint(10, 45)} min",
                        tipo=random.choice(catalogos["tipo_tema"]),
                        orden=t_orden,
                    )
                    for b_orden in range(1, random.randint(2, 4)):
                        tipo_bloque = random.choice(catalogos["tipo_bloque"])
                        extra = {}
                        if tipo_bloque.codigo == "texto-video":
                            extra["video_url"] = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
                        elif tipo_bloque.codigo in ("texto-tarjetas", "texto-elemento-dinamico"):
                            extra["items"] = [fake.sentence(nb_words=4) for _ in range(3)]
                        elif tipo_bloque.codigo in ("texto-paneles", "texto-presentacion-paneles"):
                            extra["filas"] = [[fake.word(), fake.word()] for _ in range(3)]
                        ContenidoBloque.objects.create(
                            tema=tema,
                            tipo=tipo_bloque,
                            orden=b_orden,
                            texto=fake.paragraph(nb_sentences=3),
                            **extra,
                        )
        return cursos

    # ------------------------------------------------------------------
    def seed_competencia_curso(self, competencias, cursos, niveles):
        self.stdout.write("Competencias por curso...")
        for curso in cursos:
            for competencia in random.sample(competencias, k=random.randint(1, 3)):
                CompetenciaCurso.objects.get_or_create(
                    competencia=competencia,
                    curso=curso,
                    defaults={"nivel": random.choice(niveles)},
                )

    # ------------------------------------------------------------------
    def seed_competencia_puesto(self, competencias, puestos, niveles):
        self.stdout.write("Competencias por puesto...")
        for puesto in puestos:
            for competencia in random.sample(competencias, k=random.randint(1, 2)):
                CompetenciaPuesto.objects.get_or_create(
                    competencia=competencia,
                    puesto=puesto,
                    defaults={"nivel": random.choice(niveles)},
                )

    # ------------------------------------------------------------------
    def seed_rutas(self, competencias, cursos, niveles, cantidad=3):
        self.stdout.write("Rutas de aprendizaje...")
        for i in range(cantidad):
            competencia = random.choice(competencias)
            ruta = RutaAprendizaje.objects.create(
                nombre=f"Ruta {fake.word().capitalize()} {i + 1}",
                descripcion=fake.sentence(),
                competencia=competencia,
                nivel_objetivo=random.choice(niveles),
            )
            seleccionados = random.sample(cursos, k=min(3, len(cursos)))
            for orden, curso in enumerate(seleccionados, start=1):
                RutaAprendizajeCurso.objects.create(ruta=ruta, curso=curso, orden=orden)

    # ------------------------------------------------------------------
    def seed_evaluaciones(self, cursos, tipos_evaluacion):
        self.stdout.write("Evaluaciones, preguntas y opciones...")
        for curso in cursos:
            evaluacion = Evaluacion.objects.create(
                titulo=f"Evaluación final — {curso.titulo}",
                tipo=random.choice(tipos_evaluacion),
                puntaje_minimo=70,
                curso=curso,
            )
            for p_orden in range(1, random.randint(3, 6)):
                pregunta = Pregunta.objects.create(
                    evaluacion=evaluacion,
                    texto=fake.sentence() + "?",
                    orden=p_orden,
                )
                correcta_idx = random.randint(0, 3)
                for o_orden in range(4):
                    OpcionPregunta.objects.create(
                        pregunta=pregunta,
                        texto=fake.sentence(nb_words=4),
                        orden=o_orden,
                        es_correcta=(o_orden == correcta_idx),
                    )

            for modulo in curso.modulos.filter(tiene_evaluacion=True):
                evaluacion_modulo = Evaluacion.objects.create(
                    titulo=f"Evaluación — {modulo.titulo}",
                    tipo=random.choice(tipos_evaluacion),
                    puntaje_minimo=70,
                    modulo=modulo,
                )
                for p_orden in range(1, random.randint(2, 4)):
                    pregunta = Pregunta.objects.create(
                        evaluacion=evaluacion_modulo,
                        texto=fake.sentence() + "?",
                        orden=p_orden,
                    )
                    correcta_idx = random.randint(0, 3)
                    for o_orden in range(4):
                        OpcionPregunta.objects.create(
                            pregunta=pregunta,
                            texto=fake.sentence(nb_words=4),
                            orden=o_orden,
                            es_correcta=(o_orden == correcta_idx),
                        )

    # ------------------------------------------------------------------
    def seed_periodos(self, cursos):
        self.stdout.write("Periodos...")
        hoy = timezone.localdate()
        return [
            Periodo.objects.create(
                curso=curso,
                nombre=f"Periodo {hoy.year}",
                fecha_inicio=hoy - timedelta(days=120),
                fecha_fin=hoy + timedelta(days=60),
            )
            for curso in cursos
        ]

    # ------------------------------------------------------------------
    def seed_progreso(self, usuarios, periodos):
        self.stdout.write("Inscripciones, progreso y resultados...")
        for usuario in usuarios:
            for periodo in random.sample(periodos, k=random.randint(1, min(3, len(periodos)))):
                inscripcion = InscripcionService.crear(usuario, periodo)
                if not isinstance(inscripcion, Inscripcion):
                    raise CommandError(f"No se pudo inscribir a {usuario} en {periodo}.")

                completado = random.random() < 0.6
                self.seed_avance(inscripcion, completado)
                if completado:
                    # Por el servicio, para que también acredite las competencias.
                    FinalizacionService.reevaluar(inscripcion)

                # Fechas pasadas por update(): inscrito_at es auto_now_add.
                inscrito_at = timezone.now() - timedelta(days=random.randint(61, 90))
                fechas = {"inscrito_at": inscrito_at}
                if completado:
                    fechas["completado_at"] = inscrito_at + timedelta(days=random.randint(1, 60))
                Inscripcion.objects.filter(pk=inscripcion.pk).update(**fechas)

    def seed_avance(self, inscripcion, completado):
        """Completo: todos los temas y evaluaciones aprobadas (lo que exige
        FinalizacionService). Incompleto: siempre queda al menos un tema pendiente."""
        curso = inscripcion.curso
        temas = list(Tema.objects.filter(modulo__curso=curso))
        if not completado:
            temas = random.sample(temas, k=random.randint(0, len(temas) - 1))
        for tema in temas:
            ProgresoTema.objects.create(inscripcion=inscripcion, tema=tema)

        for evaluacion in Evaluacion.objects.filter(Q(curso=curso) | Q(modulo__curso=curso)):
            total = evaluacion.preguntas.count()
            if completado:
                correctas = total
            elif random.random() < 0.5:
                correctas = random.randint(0, total)
            else:
                continue
            ResultadoEvaluacion.objects.create(
                inscripcion=inscripcion, evaluacion=evaluacion, correctas=correctas, total=total,
            )
