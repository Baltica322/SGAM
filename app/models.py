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

  def __str__(self):
    return f"{self.nombre} {self.apellido}"


class Maquinaria(models.Model):
  id_maquinaria = models.AutoField(primary_key=True)
  nombre_equipo = models.CharField(max_length=50)
  patente = models.CharField(max_length=10, blank=True, null=True)
  tarifa_hectarea = models.IntegerField()
  maquina_activa = models.BooleanField(default=True)
  id_estadomaquina = models.ForeignKey(EstadoMaquina, on_delete=models.RESTRICT)
  id_tipomaquina = models.ForeignKey(TipoMaquinaria, on_delete=models.RESTRICT)

  def __str__(self):
    return self.nombre_equipo


class Servicio(models.Model):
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
  def total_arriendo(self):
    if self.h_trabajadas is None:
        return 0

    return self.h_trabajadas * self.tarifa_aplicada

  def __str__(self):
    return (
        f"Servicio #{self.id_servicio} - Cliente: {self.id_clientepredio.nombre}"
    )

