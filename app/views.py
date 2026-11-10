from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from datetime import timedelta
from django.http import JsonResponse

from .models import (
    EstadoServicio,
    EstadoPago,
    ClientePredio,
    Maquinaria
)
from .forms import CrearArriendoForm, CrearMaquinariaForm

@login_required
def inicio(request):
    return render(request, 'inicio.html')

@login_required
def crear_arriendo(request):

    if request.method == 'POST':
        form = CrearArriendoForm(request.POST)

        if form.is_valid():
            arriendo = form.save(commit=False)

            arriendo.id_usuario = request.user

            arriendo.tarifa_aplicada = (
                arriendo.id_maquinaria.tarifa_hectarea
            )

            estado_servicio, _ = EstadoServicio.objects.get_or_create(
                nombre_estado='Programado'
            )

            estado_pago, _ = EstadoPago.objects.get_or_create(
                nombre_estado='Pendiente'
            )

            arriendo.id_estadoServicio = estado_servicio
            arriendo.id_estadopago = estado_pago

            # El plazo de pago se calcula desde el inicio del servicio.
            arriendo.fecha_vencimiento_pago = (
                arriendo.fecha_inicio.date() + timedelta(days=30)
            )

            arriendo.save()

            messages.success(
                request,
                'El arriendo se registró correctamente.'
            )

            return redirect('inicio')

    else:
        form = CrearArriendoForm()

    return render(
        request,
        'crear_arriendo.html',
        {'form': form}
    )

@login_required
def crear_maquina(request):

    if request.method == 'POST':
        form = CrearMaquinariaForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                'La maquinaria se registró correctamente.'
            )

            return redirect('crear_maquina')

    else:
        form = CrearMaquinariaForm()

    return render(
        request,
        'crear_maquina.html',
        {'form': form}
    )


@login_required
def datos_arriendo(request):

    cliente_id = request.GET.get('cliente')
    maquinaria_id = request.GET.get('maquinaria')

    datos = {}

    if cliente_id:
        cliente = ClientePredio.objects.filter(
            id_clientepredio=cliente_id
        ).first()

        if cliente:
            datos['cliente'] = {
                'nombre': cliente.nombre,
                'apellido': cliente.apellido,
                'correo': cliente.correo,
                'telefono': cliente.telefono,
                'direccion': cliente.direccion_predio,
            }

    if maquinaria_id:
        maquinaria = Maquinaria.objects.filter(
            id_maquinaria=maquinaria_id,
            maquina_activa=True
        ).select_related(
            'id_tipomaquina',
            'id_estadomaquina'
        ).first()

        if maquinaria:
            datos['maquinaria'] = {
                'nombre': maquinaria.nombre_equipo,
                'patente': maquinaria.patente or 'No registrada',
                'tipo': maquinaria.id_tipomaquina.nombre_tipo,
                'estado': maquinaria.id_estadomaquina.nombre_estado,
                'tarifa': maquinaria.tarifa_hectarea,
            }

    return JsonResponse(datos)