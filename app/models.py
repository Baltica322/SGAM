from datetime import timezone as utc_timezone
from decimal import Decimal, ROUND_HALF_UP

from django.core.validators import MinValueValidator
from django.db import models
from django.conf import settings
from django.utils import timezone
from django.db.models import Exists, OuterRef

class TipoMaquinaria(models.Model):
  id_tipomaquina = models.AutoField(primary_key=True)
  nombre_tipo = models.CharField(max_length=20)

  def __str__(self):
    return self.nombre_tipo


class EstadoMaquina(models.Model):
  id_estadomaquina = models.AutoField(primary_key=True)
  nombre_estado = models.CharField(max_length=20)

  def __str__(self):
    return self.nombre_estado


class EstadoServicio(models.Model):
  id_estadoServicio = models.AutoField(primary_key=True)
  nombre_estado = models.CharField(max_length=20)

  def __str__(self):
    return self.nombre_estado


class EstadoPago(models.Model):
  id_estadopago = models.AutoField(primary_key=True)
  nombre_estado = models.CharField(max_length=20)

  def __str__(self):
    return self.nombre_estado


class Roles(models.Model):
  id_rol = models.AutoField(primary_key=True)
  nombre_rol = models.CharField(max_length=20)

  def __str__(self):
    return self.nombre_rol


class Usuario(models.Model):
  id_usuario = models.AutoField(primary_key=True)
  nombre = models.CharField(max_length=50)
  correo = models.CharField(max_length=100)
  contraseña_hash = models.CharField(max_length=255)
  activo = models.BooleanField(default=True)
  id_rol = models.ForeignKey(Roles, on_delete=models.RESTRICT)

  def __str__(self):
    return self.nombre


class ClientePredio(models.Model):
  id_clientepredio = models.AutoField(primary_key=True)
  nombre = models.CharField(max_length=50)
  apellido = models.CharField(max_length=50)
  correo = models.CharField(max_length=50)
  telefono = models.CharField(max_length=12)
  direccion_predio = models.CharField(max_length=50)
  activo = models.BooleanField(default=True)

  def __str__(self):
    return f"{self.nombre} {self.apellido}"


class UnidadCobro(models.TextChoices):
  HECTAREA = 'hectarea', 'Hectárea'
  HORA = 'hora', 'Hora'


class Maquinaria(models.Model):
  id_maquinaria = models.AutoField(primary_key=True)
  nombre_equipo = models.CharField(max_length=50)
  patente = models.CharField(max_length=10, blank=True, null=True)
  tarifa_hectarea = models.IntegerField()
  tarifa_hora = models.PositiveIntegerField(
    blank=True, null=True, validators=[MinValueValidator(1)],
  )
  foto = models.ImageField(upload_to="maquinaria/", blank=True)
  maquina_activa = models.BooleanField(default=True)
  id_estadomaquina = models.ForeignKey(EstadoMaquina, on_delete=models.RESTRICT)
  id_tipomaquina = models.ForeignKey(TipoMaquinaria, on_delete=models.RESTRICT)

  def __str__(self):
    return self.nombre_equipo


class TipoServicio(models.Model):
  nombre = models.CharField(max_length=80, unique=True)
  unidad_cobro = models.CharField(max_length=8, choices=UnidadCobro, default=UnidadCobro.HECTAREA)
  tipos_maquinaria = models.ManyToManyField(
    TipoMaquinaria, blank=True, related_name='servicios_compatibles',
    verbose_name='Tipos de maquinaria compatibles',
  )
  activo = models.BooleanField(default=True)

  class Meta:
    ordering = ['nombre']
    verbose_name = 'tipo de servicio'
    verbose_name_plural = 'tipos de servicios'

  def __str__(self):
    return self.nombre


class Servicio(models.Model):
  tipo_servicio = models.ForeignKey(
    TipoServicio, on_delete=models.PROTECT, null=True, blank=True
  )
  id_servicio = models.AutoField(primary_key=True)
  fecha_inicio = models.DateTimeField()
  fecha_termino = models.DateTimeField(blank=True, null=True)
  h_trabajadas = models.DecimalField(
    max_digits=8,
    decimal_places=2,
    blank=True,
    null=True
  )
  tarifa_aplicada = models.IntegerField()
  unidad_cobro = models.CharField(max_length=8, choices=UnidadCobro, default=UnidadCobro.HECTAREA)
  id_estadoServicio = models.ForeignKey(
      EstadoServicio, on_delete=models.RESTRICT
  )
  id_estadopago = models.ForeignKey(EstadoPago, on_delete=models.RESTRICT)
  id_usuario = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    on_delete=models.RESTRICT
  )
  id_clientepredio = models.ForeignKey(
      ClientePredio, on_delete=models.RESTRICT
  )
  id_maquinaria = models.ForeignKey(Maquinaria, on_delete=models.RESTRICT)
  fecha_pago = models.DateTimeField(blank=True, null=True)
  fecha_vencimiento_pago = models.DateTimeField(blank=True, null=True)

  @property
  def cobro_por_hora(self):
    return self.unidad_cobro == UnidadCobro.HORA

  @property
  def cantidad_cobrable(self):
    # Ambos modos guardan su cantidad en el campo decimal existente.
    if self.h_trabajadas is not None or not self.cobro_por_hora:
        return self.h_trabajadas
    # Compatibilidad con arriendos horarios anteriores, sin cantidad pactada.
    if not self.fecha_inicio or not self.fecha_termino:
        return None
    if self.id_estadoServicio.nombre_estado.strip().lower() != 'finalizado':
        return None
    inicio = self.fecha_inicio.astimezone(utc_timezone.utc)
    termino = self.fecha_termino.astimezone(utc_timezone.utc)
    segundos = Decimal(str((termino - inicio).total_seconds()))
    return segundos / Decimal('3600') if segundos > 0 else None

  @property
  def total_arriendo(self):
    cantidad = self.cantidad_cobrable
    if cantidad is None:
        return 0
    monto = cantidad * self.tarifa_aplicada
    if self.cobro_por_hora:
        return monto.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return monto

  @property
  def estado_cobro(self):
    estado = self.id_estadopago.nombre_estado
    if estado.strip().lower() == 'pendiente' and getattr(self, 'tiene_abonos', False):
      return 'Parcial'
    return estado

  def __str__(self):
    return (
        f"Servicio #{self.id_servicio} - Cliente: {self.id_clientepredio.nombre}"
    )



class Abono(models.Model):
    servicio = models.ForeignKey(
        Servicio, on_delete=models.PROTECT, related_name='abonos'
    )
    monto = models.DecimalField(
        max_digits=18, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    registrado_en = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    referencia = models.UUIDField(unique=True, editable=False)

    class Meta:
        ordering = ['-registrado_en', '-pk']
        constraints = [
            models.CheckConstraint(condition=models.Q(monto__gt=0), name='abono_monto_positivo'),
        ]


class Mantencion(models.Model):
    maquinaria = models.ForeignKey(Maquinaria, on_delete=models.PROTECT, related_name='mantenciones')
    fecha = models.DateField(default=timezone.localdate)
    descripcion = models.CharField(max_length=500)
    costo = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )
    proxima_fecha = models.DateField(null=True, blank=True)
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name = 'mantención'
        verbose_name_plural = 'mantenciones'
        constraints = [
            models.CheckConstraint(condition=models.Q(costo__gte=0), name='mantencion_costo_no_negativo'),
            models.CheckConstraint(
                condition=models.Q(proxima_fecha__isnull=True) | models.Q(proxima_fecha__gte=models.F('fecha')),
                name='mantencion_proxima_fecha_valida',
            ),
        ]
