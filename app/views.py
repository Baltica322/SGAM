from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from datetime import timedelta
from django.http import JsonResponse
from django.db.models import Q
from django.db import transaction

from django.utils import timezone
from django.db.models import Exists, OuterRef

from django.shortcuts import get_object_or_404
from django.db.models.deletion import RestrictedError
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_datetime

from .models import (
    EstadoServicio,
    EstadoPago,
    ClientePredio,
    Maquinaria,
    TipoMaquinaria,
    Servicio,
    EstadoMaquina
)
from .forms import CrearArriendoForm, CrearMaquinariaForm

@login_required
def inicio(request):
    return render(request, 'inicio.html')

@login_required
def registrar_arriendo(request):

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

            return redirect('arriendos')

    else:
        form = CrearArriendoForm()

    return render(request, 'registrar_arriendo.html', {'form': form})

@login_required
def arriendos(request):

    # Obtener parámetros del buscador
    busqueda = request.GET.get('buscar', '').strip()
    estado_id = request.GET.get('estado', '').strip()

    # Consulta principal
    lista_arriendos = Servicio.objects.select_related(
        'id_clientepredio',
        'id_maquinaria',
        'id_estadoServicio',
        'id_estadopago'
    )

    # Indicadores generales, sin aplicar filtros
    total_arriendos = lista_arriendos.count()

    programados = lista_arriendos.filter(
        id_estadoServicio__nombre_estado__iexact='Programado'
    ).count()

    finalizados = lista_arriendos.filter(
        id_estadoServicio__nombre_estado__iexact='Finalizado'
    ).count()

    # Buscar por cliente, predio o maquinaria
    if busqueda:
        lista_arriendos = lista_arriendos.filter(
            Q(id_clientepredio__nombre__icontains=busqueda) |
            Q(id_clientepredio__apellido__icontains=busqueda) |
            Q(id_clientepredio__direccion_predio__icontains=busqueda) |
            Q(id_maquinaria__nombre_equipo__icontains=busqueda) |
            Q(id_maquinaria__patente__icontains=busqueda)
        )

    # Filtrar por estado del servicio
    if estado_id.isdigit():
        lista_arriendos = lista_arriendos.filter(
            id_estadoServicio_id=int(estado_id)
        )

    lista_arriendos = lista_arriendos.order_by('-fecha_inicio')

    # Estados disponibles para el filtro
    estados = EstadoServicio.objects.all().order_by('nombre_estado')

    contexto = {
        'arriendos': lista_arriendos,
        'estados': estados,
        'busqueda': busqueda,
        'estado_seleccionado': estado_id,
        'total_arriendos': total_arriendos,
        'programados': programados,
        'finalizados': finalizados,
        'total_filtrados': lista_arriendos.count(),
    }

    return render(request, 'arriendos.html', contexto)

@login_required
def editar_arriendo(request, arriendo_id):
    arriendo = get_object_or_404(Servicio, pk=arriendo_id)

    # Evitar modificaciones en servicios finalizados o cancelados.
    if arriendo.id_estadoServicio.nombre_estado.lower() in [
        'finalizado', 'cancelado'
    ]:
        messages.error(
            request,
            'No se puede editar un arriendo finalizado o cancelado.'
        )
        return redirect('calendario_arriendos')

    if request.method == 'POST':
        form = CrearArriendoForm(request.POST, instance=arriendo)

        if form.is_valid():
            with transaction.atomic():
                arriendo_editado = form.save(commit=False)

                # Actualizar tarifa según la maquinaria seleccionada.
                arriendo_editado.tarifa_aplicada = (
                    arriendo_editado.id_maquinaria.tarifa_hectarea
                )

                # Actualizar vencimiento de pago.
                arriendo_editado.fecha_vencimiento_pago = (
                    arriendo_editado.fecha_inicio + timedelta(days=30)
                )

                arriendo_editado.save()

            messages.success(
                request,
                'El arriendo se actualizó correctamente.'
            )
            return redirect('calendario_arriendos')
    else:
        form = CrearArriendoForm(instance=arriendo)

    return render(request, 'editar_arriendo.html', {
        'form': form,
        'arriendo': arriendo
    })

@login_required
@require_POST
def eliminar_arriendo(request, arriendo_id):
    arriendo = get_object_or_404(Servicio, pk=arriendo_id)

    estado_servicio = arriendo.id_estadoServicio.nombre_estado.lower()
    estado_pago = arriendo.id_estadopago.nombre_estado.lower()

    if estado_servicio != 'programado':
        messages.error(
            request,
            'Solo se pueden eliminar arriendos programados.'
        )
        return redirect('arriendos')

    if estado_pago != 'pendiente':
        messages.error(
            request,
            'No se puede eliminar un arriendo que tenga pagos registrados.'
        )
        return redirect('arriendos')

    arriendo.delete()

    messages.success(
        request,
        'El arriendo se eliminó correctamente.'
    )

    return redirect('arriendos')


@login_required
def calendario_arriendos(request):
    return render(request, 'calendario_arriendos.html')


@login_required
def eventos_arriendos(request):

    inicio = parse_datetime(request.GET.get('start', ''))
    termino = parse_datetime(request.GET.get('end', ''))

    if not inicio or not termino or termino <= inicio:
        return JsonResponse(
            {'error': 'Rango de fechas inválido.'},
            status=400
        )

    # Convertir fechas a la zona horaria de Django.
    if timezone.is_naive(inicio):
        inicio = timezone.make_aware(inicio)

    if timezone.is_naive(termino):
        termino = timezone.make_aware(termino)

    # Obtener reservas que coinciden con el período visible.
    reservas = Servicio.objects.select_related(
        'id_clientepredio',
        'id_maquinaria',
        'id_estadoServicio',
        'id_estadopago'
    ).filter(
        fecha_inicio__lt=termino
    ).filter(
        Q(fecha_termino__gt=inicio) |
        Q(fecha_termino__isnull=True)
    )

    eventos = []

    colores = {
        'programado': '#2563eb',
        'en curso': '#d97706',
        'finalizado': '#15803d',
        'cancelado': '#64748b'
    }

    for reserva in reservas:

        estado = reserva.id_estadoServicio.nombre_estado
        color = colores.get(estado.lower(), '#2b6046')

        eventos.append({
            'id': str(reserva.pk),

            'title': (
                f'{reserva.id_maquinaria.nombre_equipo} - '
                f'{reserva.id_clientepredio.nombre} '
                f'{reserva.id_clientepredio.apellido}'
            ),

            'start': reserva.fecha_inicio.isoformat(),

            'end': (
                reserva.fecha_termino.isoformat()
                if reserva.fecha_termino else None
            ),

            'backgroundColor': color,
            'borderColor': color,

            'extendedProps': {
                'cliente': (
                    f'{reserva.id_clientepredio.nombre} '
                    f'{reserva.id_clientepredio.apellido}'
                ),
                'predio': reserva.id_clientepredio.direccion_predio,
                'maquinaria': reserva.id_maquinaria.nombre_equipo,
                'patente': reserva.id_maquinaria.patente or 'Sin patente',
                'estado': estado,
                'pago': reserva.id_estadopago.nombre_estado,
                'hectareas': str(reserva.h_trabajadas or 0),
                'tarifa': reserva.tarifa_aplicada,
                'total': float(reserva.total_arriendo),
                'sinTermino': reserva.fecha_termino is None
            }
        })

    return JsonResponse(eventos, safe=False)


@login_required
def maquinarias(request):

    # Obtener parámetros de búsqueda
    busqueda = request.GET.get('buscar', '').strip()
    tipo_id = request.GET.get('tipo', '').strip()

    # Obtener maquinaria con sus relaciones
    ahora = timezone.now()

    arriendos_vigentes = Servicio.objects.filter(
        id_maquinaria=OuterRef('pk'),
        fecha_inicio__lte=ahora
    ).filter(
        Q(fecha_termino__gte=ahora) |
        Q(fecha_termino__isnull=True)
    ).exclude(
        id_estadoServicio__nombre_estado__iexact='Finalizado'
    ).exclude(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    )

    maquinas = Maquinaria.objects.select_related(
        'id_tipomaquina',
        'id_estadomaquina'
    ).annotate(
        esta_arrendada=Exists(arriendos_vigentes)
    )

    # Filtrar por nombre o patente
    if busqueda:
        maquinas = maquinas.filter(
            Q(nombre_equipo__icontains=busqueda) |
            Q(patente__icontains=busqueda)
        )

    # Filtrar por tipo de maquinaria
    if tipo_id.isdigit():
        maquinas = maquinas.filter(
            id_tipomaquina_id=int(tipo_id)
        )

    # Ordenar alfabéticamente
    maquinas = maquinas.order_by('nombre_equipo')

    # Indicadores generales (sin aplicar filtros)
    total_maquinas = Maquinaria.objects.count()

    disponibles = Maquinaria.objects.filter(
        maquina_activa=True
    ).count()

    no_disponibles = Maquinaria.objects.filter(
        maquina_activa=False
    ).count()

    # Obtener los tipos de maquinaria
    tipos = TipoMaquinaria.objects.all().order_by(
        'nombre_tipo'
    )

    estados_maquina = EstadoMaquina.objects.all().order_by(
    'nombre_estado'
    )

    contexto = {
        'maquinas': maquinas,
        'tipos': tipos,
        'busqueda': busqueda,
        'tipo_seleccionado': tipo_id,
        'total_maquinas': total_maquinas,
        'disponibles': disponibles,
        'no_disponibles': no_disponibles,
        'estados_maquina': estados_maquina,
    }

    return render(
        request,
        'maquinarias.html',
        contexto
    )


@login_required
def detalle_maquina(request, maquina_id):

    maquina = get_object_or_404(
        Maquinaria.objects.select_related(
            'id_tipomaquina',
            'id_estadomaquina'
        ),
        pk=maquina_id
    )

    return render(
        request,
        'detalle_maquina.html',
        {'maquina': maquina}
    )


@login_required
def editar_maquina(request, maquina_id):

    maquina = get_object_or_404(
        Maquinaria,
        pk=maquina_id
    )

    if request.method == 'POST':
        form = CrearMaquinariaForm(
            request.POST,
            instance=maquina
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                'La maquinaria se actualizó correctamente.'
            )

            return redirect('maquinarias')

    else:
        form = CrearMaquinariaForm(
            instance=maquina
        )

    return render(
        request,
        'editar_maquina.html',
        {
            'form': form,
            'maquina': maquina
        }
    )


@login_required
@require_POST
def eliminar_maquina(request, maquina_id):

    maquina = get_object_or_404(
        Maquinaria,
        pk=maquina_id
    )

    nombre_maquina = maquina.nombre_equipo

    try:
        maquina.delete()

        messages.success(
            request,
            f'La maquinaria "{nombre_maquina}" fue eliminada correctamente.'
        )

    except RestrictedError:

        messages.error(
            request,
            'No se puede eliminar esta maquinaria porque tiene '
            'arriendos registrados. Puedes desactivarla para '
            'conservar el historial.'
        )

    return redirect('maquinarias')

@login_required
@require_POST
def cambiar_estado_maquina(request, maquina_id):

    maquina = get_object_or_404(
        Maquinaria,
        pk=maquina_id
    )

    estado_id = request.POST.get('estado')

    estado = get_object_or_404(
        EstadoMaquina,
        pk=estado_id
    )

    maquina.id_estadomaquina = estado
    maquina.save(update_fields=['id_estadomaquina'])

    messages.success(
        request,
        f'El estado de "{maquina.nombre_equipo}" '
        f'se actualizó a "{estado.nombre_estado}".'
    )

    return redirect('maquinarias')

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
            id_maquinaria=maquinaria_id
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
                'habilitada': maquinaria.maquina_activa
            }

    return JsonResponse(datos)