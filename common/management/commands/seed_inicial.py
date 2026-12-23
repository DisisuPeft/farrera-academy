import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from common.datos_iniciales import sembrar_catalogos, sembrar_roles
from sistema.models import Dependencia, Empresa
from user.models import Role, UserCustomize

# variable de entorno -> campo de UserCustomize
VARIABLES_ADMIN = {
    "SEED_ADMIN_NUM_COLAB": "num_colab",
    "SEED_ADMIN_EMAIL": "email",
    "SEED_ADMIN_PASSWORD": "password",
    "SEED_ADMIN_NOMBRE": "nombre",
    "SEED_ADMIN_APELLIDO_PATERNO": "apellido_paterno",
    "SEED_ADMIN_CURP": "curp",
    "SEED_ADMIN_RFC": "rfc",
}


class Command(BaseCommand):
    help = (
        "Carga lo mínimo para arrancar el sistema: catálogos, tipos de bloque, roles, "
        "navegación, empresa y dependencia base, y el superusuario definido en las "
        "variables SEED_ADMIN_*. Se puede ejecutar varias veces sin duplicar datos."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        sembrar_catalogos()
        self.stdout.write("Catálogos listos.")
        sembrar_roles()
        self.stdout.write("Roles listos.")
        call_command("seed_tipos_bloque", stdout=self.stdout)
        call_command("seed_navegacion", stdout=self.stdout)
        dependencia = self._sembrar_empresa()
        self._sembrar_superusuario(dependencia)
        self.stdout.write(self.style.SUCCESS("Datos iniciales cargados correctamente."))

    def _sembrar_empresa(self):
        # Si ya hay alguna empresa se usa esa: pudo haberse renombrado desde la
        # interfaz, y buscarla por nombre crearía un duplicado.
        empresa = Empresa.objects.order_by("id").first()
        if empresa is None:
            razon_social = os.environ.get("SEED_EMPRESA_RAZON_SOCIAL", "").strip() or "Farrera Academy"
            empresa = Empresa.objects.create(
                razon_social=razon_social, slug=slugify(razon_social)[:50],
            )
            self.stdout.write(f"Creada empresa: {empresa.razon_social}")

        dependencia = Dependencia.objects.filter(empresa=empresa).order_by("id").first()
        if dependencia is None:
            nombre = os.environ.get("SEED_DEPENDENCIA_NOMBRE", "").strip() or "Dirección General"
            dependencia = Dependencia.objects.create(nombre=nombre, empresa=empresa)
            self.stdout.write(f"Creada dependencia: {dependencia.nombre}")
        return dependencia

    def _sembrar_superusuario(self, dependencia):
        valores = {var: os.environ.get(var, "") for var in VARIABLES_ADMIN}
        # La contraseña se respeta tal cual; en el resto un espacio es un descuido.
        valores = {var: v if var == "SEED_ADMIN_PASSWORD" else v.strip() for var, v in valores.items()}

        if not any(valores.values()):
            self.stdout.write(self.style.WARNING(
                "Sin variables SEED_ADMIN_*: no se creó superusuario."
            ))
            return

        faltantes = [var for var, valor in valores.items() if not valor]
        if faltantes:
            raise CommandError(f"Faltan variables para crear el superusuario: {', '.join(faltantes)}")

        datos = {campo: valores[var] for var, campo in VARIABLES_ADMIN.items()}
        try:
            datos["num_colab"] = int(datos["num_colab"])
        except ValueError:
            raise CommandError("SEED_ADMIN_NUM_COLAB debe ser un número entero.")

        if UserCustomize.objects.filter(num_colab=datos["num_colab"]).exists():
            self.stdout.write(self.style.WARNING(
                f"El usuario con num_colab={datos['num_colab']} ya existe, no se modifica."
            ))
            return

        password = datos.pop("password")
        usuario = UserCustomize(
            **datos, fecha_alta=timezone.localdate(), dependencia=dependencia,
        )
        try:
            validate_password(password, usuario)
            # `password` se excluye porque create_superuser es quien la cifra.
            usuario.full_clean(exclude=["password"])
        except ValidationError as error:
            raise CommandError(f"Superusuario inválido: {'; '.join(error.messages)}")

        usuario = UserCustomize.objects.create_superuser(
            password=password, fecha_alta=usuario.fecha_alta, dependencia=dependencia, **datos,
        )
        usuario.roles.add(Role.objects.get(nombre="Administrador"))
        self.stdout.write(f"Creado superusuario num_colab={usuario.num_colab}")
