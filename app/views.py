from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from datetime import timedelta
from django.http import JsonResponse
from django.db.models import Q, Count
from django.db import transaction

from django.utils import timezone
from django.db.models import Exists, OuterRef

from django.shortcuts import get_object_or_404
from django.db.models.deletion import RestrictedError
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_datetime
from .utils import actualizar_estados_arriendos

from collections import defaultdict
from decimal import Decimal

from .models import (
    EstadoServicio,
    EstadoPago,
    ClientePredio,
    Maquinaria,
    TipoMaquinaria,
    Servicio,
    EstadoMaquina
)
from .forms import CrearArriendoForm, CrearMaquinariaForm, ClientePredioForm


@login_required
def inicio(request):
    actualizar_estados_arriendos()

    ahora = timezone.now()
    inicio_mes = ahora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    limite_proximos = ahora + timedelta(days=7)

    # 1. Arriendos vigentes ahora mismo (en faena)
    arriendos_vigentes_qs = Servicio.objects.select_related(
        'id_clientepredio',
        'id_maquinaria',
        'id_maquinaria__id_tipomaquina',
        'id_estadoServicio',
        'id_estadopago'
    ).filter(
        id_estadoServicio__nombre_estado__iexact='En curso'
    ).order_by('fecha_inicio')

    ids_maquinas_arrendadas = list(
        arriendos_vigentes_qs.values_list('id_maquinaria_id', flat=True).distinct()
    )

    # 2. Métricas de maquinaria (reales)
    total_maquinas = Maquinaria.objects.count()

    maquinas_disponibles = Maquinaria.objects.filter(
        maquina_activa=True,
        id_estadomaquina__nombre_estado__iexact='Operativa'
    ).exclude(
        pk__in=ids_maquinas_arrendadas
    ).count()

    en_faena = len(ids_maquinas_arrendadas)

    en_mantencion = Maquinaria.objects.filter(
        Q(maquina_activa=False) | ~Q(id_estadomaquina__nombre_estado__iexact='Operativa')
    ).count()

    # 3. KPIs de operación
    arriendos_mes = Servicio.objects.filter(
        fecha_inicio__gte=inicio_mes
    ).exclude(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    ).count()

    maquina_mas_usada_obj = (
        Servicio.objects.exclude(id_estadoServicio__nombre_estado__iexact='Cancelado')
        .values('id_maquinaria__nombre_equipo')
        .annotate(total_usos=Count('id_servicio'))
        .order_by('-total_usos')
        .first()
    )
    maquina_top = (
        f"{maquina_mas_usada_obj['id_maquinaria__nombre_equipo']} ({maquina_mas_usada_obj['total_usos']})"
        if maquina_mas_usada_obj else "Sin registros aún"
    )

    # 4. Alertas de impago (plazo de 30 días vencido)
    servicios_impagos = Servicio.objects.select_related(
        'id_clientepredio',
        'id_maquinaria',
        'id_estadopago',
        'id_estadoServicio',
    ).exclude(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    ).exclude(
        id_estadopago__nombre_estado__iexact='Pagado'
    ).filter(
        fecha_vencimiento_pago__lt=ahora
    ).order_by('fecha_vencimiento_pago')

    alertas_impago = []
    monto_vencido_total = Decimal('0')
    for s in servicios_impagos:
        monto = Decimal(str(s.total_arriendo))
        monto_vencido_total += monto
        dias_atraso = max((ahora.date() - timezone.localtime(s.fecha_vencimiento_pago).date()).days, 1)
        alertas_impago.append({
            'id': s.pk,
            'cliente': f"{s.id_clientepredio.nombre} {s.id_clientepredio.apellido}",
            'maquinaria': s.id_maquinaria.nombre_equipo,
            'patente': s.id_maquinaria.patente or 'Sin patente',
            'dias_atraso': dias_atraso,
            'monto': monto,
        })

    # 5. Próximas acciones reales
    proximos_servicios = Servicio.objects.select_related(
        'id_clientepredio',
        'id_maquinaria',
    ).filter(
        fecha_inicio__gt=ahora,
        id_estadoServicio__nombre_estado__iexact='Programado'
    ).order_by('fecha_inicio')[:3]

    cobros_por_vencer = Servicio.objects.select_related(
        'id_clientepredio',
    ).exclude(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    ).exclude(
        id_estadopago__nombre_estado__iexact='Pagado'
    ).filter(
        fecha_vencimiento_pago__gte=ahora,
        fecha_vencimiento_pago__lte=limite_proximos
    ).order_by('fecha_vencimiento_pago')[:2]

    maquinas_taller = Maquinaria.objects.select_related(
        'id_estadomaquina'
    ).filter(
        Q(maquina_activa=False) | ~Q(id_estadomaquina__nombre_estado__iexact='Operativa')
    )[:2]

    contexto = {
        'total_maquinas': total_maquinas,
        'maquinas_disponibles': maquinas_disponibles,
        'en_faena': en_faena,
        'en_mantencion': en_mantencion,
        'arriendos_mes': arriendos_mes,
        'maquina_top': maquina_top,
        'alertas_impago': alertas_impago[:4],
        'total_vencidos_count': len(alertas_impago),
        'monto_vencido_total': monto_vencido_total,
        'servicios_en_terreno': arriendos_vigentes_qs[:4],
        'proximos_servicios': proximos_servicios,
        'cobros_por_vencer': cobros_por_vencer,
        'maquinas_taller': maquinas_taller,
    }

    return render(request, 'inicio.html', contexto)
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
                arriendo.fecha_inicio + timedelta(days=30)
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

    actualizar_estados_arriendos()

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


@login_required
def eventos_arriendos(request):

    actualizar_estados_arriendos()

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
@require_POST
def cambiar_estado_arriendo(request, arriendo_id):

    actualizar_estados_arriendos()

    accion = request.POST.get('accion', '').strip()

    transiciones = {
        'finalizar': ('en curso', 'Finalizado'),
        'cancelar': ('programado', 'Cancelado'),
    }

    if accion not in transiciones:
        return JsonResponse({
            'error': 'Acción no válida.'
        }, status=400)

    with transaction.atomic():

        arriendo = get_object_or_404(
            Servicio.objects.select_for_update(),
            pk=arriendo_id
        )

        estado_actual = (
            arriendo.id_estadoServicio.nombre_estado
            .strip().lower()
        )

        estado_requerido, nuevo_estado = transiciones[accion]

        if estado_actual != estado_requerido:
            return JsonResponse({
                'error': 'El cambio de estado no está permitido.'
            }, status=400)

        # Validar cancelación
        if accion == 'cancelar':

            estado_pago = (
                arriendo.id_estadopago.nombre_estado
                .strip().lower()
            )

            if estado_pago != 'pendiente':
                return JsonResponse({
                    'error': (
                        'No se puede cancelar un arriendo '
                        'con pagos registrados.'
                    )
                }, status=400)

        estado = EstadoServicio.objects.filter(
            nombre_estado__iexact=nuevo_estado
        ).first()

        if not estado:
            return JsonResponse({
                'error': 'El estado solicitado no existe.'
            }, status=400)

        arriendo.id_estadoServicio = estado

        # Registrar fecha real de término.
        if accion == 'finalizar':
            arriendo.fecha_termino = timezone.now()

            arriendo.save(
                update_fields=[
                    'id_estadoServicio',
                    'fecha_termino'
                ]
            )

        else:
            arriendo.save(
                update_fields=['id_estadoServicio']
            )

    return JsonResponse({
        'success': True,
        'estado': nuevo_estado,
        'mensaje': 'Estado actualizado correctamente.'
    })

@login_required
def maquinarias(request):

    actualizar_estados_arriendos()

    # Obtener parámetros de búsqueda
    busqueda = request.GET.get('buscar', '').strip()
    tipo_id = request.GET.get('tipo', '').strip()

    # Obtener maquinaria con sus relaciones
    ahora = timezone.now()

    arriendos_vigentes = Servicio.objects.filter(
        id_maquinaria=OuterRef('pk'),
        id_estadoServicio__nombre_estado__iexact='En curso'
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
def clientes(request):

    busqueda = request.GET.get('buscar', '').strip()

    lista_clientes = ClientePredio.objects.all()

    total_clientes = lista_clientes.count()

    if busqueda:
        lista_clientes = lista_clientes.filter(
            Q(nombre__icontains=busqueda) |
            Q(apellido__icontains=busqueda) |
            Q(telefono__icontains=busqueda) |
            Q(correo__icontains=busqueda) |
            Q(direccion_predio__icontains=busqueda)
        )

    lista_clientes = lista_clientes.order_by('nombre', 'apellido')

    return render(request, 'clientes.html', {
        'clientes': lista_clientes,
        'busqueda': busqueda,
        'total_clientes': total_clientes,
        'total_filtrados': lista_clientes.count()
    })


# ==========================================
# REGISTRAR CLIENTE
# ==========================================

@login_required
def registrar_cliente(request):

    if request.method == 'POST':
        form = ClientePredioForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                'El cliente y su predio se registraron correctamente.'
            )

            return redirect('clientes')

    else:
        form = ClientePredioForm()

    return render(request, 'form_cliente.html', {
        'form': form,
        'modo': 'registrar'
    })


# ==========================================
# EDITAR CLIENTE
# ==========================================

@login_required
def editar_cliente(request, cliente_id):

    cliente = get_object_or_404(
        ClientePredio,
        pk=cliente_id
    )

    if request.method == 'POST':
        form = ClientePredioForm(
            request.POST,
            instance=cliente
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                'Los datos del cliente se actualizaron correctamente.'
            )

            return redirect('clientes')

    else:
        form = ClientePredioForm(instance=cliente)

    return render(request, 'form_cliente.html', {
        'form': form,
        'cliente': cliente,
        'modo': 'editar'
    })


# ==========================================
# ELIMINAR CLIENTE
# ==========================================

@login_required
@require_POST
def eliminar_cliente(request, cliente_id):

    cliente = get_object_or_404(
        ClientePredio,
        pk=cliente_id
    )

    # No eliminar clientes asociados a arriendos.
    tiene_arriendos = Servicio.objects.filter(
        id_clientepredio=cliente
    ).exists()

    if tiene_arriendos:
        messages.error(
            request,
            'No se puede eliminar este cliente porque tiene arriendos registrados.'
        )

        return redirect('clientes')

    try:
        cliente.delete()

        messages.success(
            request,
            'El cliente se eliminó correctamente.'
        )

    except RestrictedError:
        messages.error(
            request,
            'No se puede eliminar el cliente porque está asociado a otros registros.'
        )

    return redirect('clientes')


# ==========================================
# REPORTES Y CONTROL DE PAGOS
# ==========================================

@login_required
def reportes_pagos(request):

    actualizar_estados_arriendos()

    hoy = timezone.now()

    arriendos = (
        Servicio.objects
        .select_related(
            'id_clientepredio',
            'id_maquinaria',
            'id_estadopago',
            'id_estadoServicio'
        )
        .order_by('-fecha_inicio')
    )

    total_facturado = 0
    total_recaudado = 0
    total_pendiente = 0
    total_vencido = 0

    cantidad_pagados = 0
    cantidad_pendientes = 0
    cantidad_vencidos = 0

    registros = []

    for arriendo in arriendos:

        monto = arriendo.total_arriendo

        estado_pago = (
            arriendo.id_estadopago.nombre_estado
            .strip()
            .lower()
        )

        estado_servicio = (
            arriendo.id_estadoServicio.nombre_estado
            .strip()
            .lower()
        )

        # No considerar arriendos cancelados
        if estado_servicio == 'cancelado':
            continue

        pagado = estado_pago == 'pagado'

        vencido = (
            not pagado
            and arriendo.fecha_vencimiento_pago is not None
            and arriendo.fecha_vencimiento_pago < hoy
        )

        total_facturado += monto

        if pagado:
            total_recaudado += monto
            cantidad_pagados += 1
            estado_visual = 'Pagado'

        elif vencido:
            total_pendiente += monto
            total_vencido += monto
            cantidad_pendientes += 1
            cantidad_vencidos += 1
            estado_visual = 'Vencido'

        else:
            total_pendiente += monto
            cantidad_pendientes += 1
            estado_visual = 'Pendiente'

        registros.append({
            'id': arriendo.pk,
            'cliente': str(arriendo.id_clientepredio),
            'maquinaria': arriendo.id_maquinaria.nombre_equipo,
            'fecha_inicio': arriendo.fecha_inicio,
            'fecha_vencimiento': arriendo.fecha_vencimiento_pago,
            'monto': monto,
            'estado': estado_visual,
            'pagado': pagado
        })

    # ==========================================
    # REPORTES COMPARATIVOS
    # ==========================================

    reporte_maquinarias = defaultdict(lambda: {
        'facturado': Decimal('0'),
        'recaudado': Decimal('0'),
        'pendiente': Decimal('0'),
        'cantidad': 0
    })

    reporte_mensual = defaultdict(lambda: {
        'facturado': Decimal('0'),
        'recaudado': Decimal('0'),
        'pendiente': Decimal('0'),
        'cantidad': 0
    })

    for arriendo in arriendos:

        estado_servicio = (
            arriendo.id_estadoServicio.nombre_estado
            .strip().lower()
        )

        if estado_servicio == 'cancelado':
            continue

        monto = Decimal(str(arriendo.total_arriendo))

        pagado = (
            arriendo.id_estadopago.nombre_estado
            .strip().lower() == 'pagado'
        )

        # REPORTE POR MAQUINARIA
        nombre_maquina = arriendo.id_maquinaria.nombre_equipo

        datos_maquina = reporte_maquinarias[nombre_maquina]

        datos_maquina['facturado'] += monto
        datos_maquina['cantidad'] += 1

        if pagado:
            datos_maquina['recaudado'] += monto
        else:
            datos_maquina['pendiente'] += monto

        # REPORTE POR MES DE INICIO DEL ARRIENDO
        fecha = timezone.localtime(arriendo.fecha_inicio)

        clave_mes = fecha.strftime('%Y-%m')

        datos_mes = reporte_mensual[clave_mes]

        datos_mes['facturado'] += monto
        datos_mes['cantidad'] += 1

        if pagado:
            datos_mes['recaudado'] += monto
        else:
            datos_mes['pendiente'] += monto

    # Ordenar maquinarias por facturación
    datos_maquinarias = sorted(
        [
            {'maquinaria': nombre, **datos}
            for nombre, datos in reporte_maquinarias.items()
        ],
        key=lambda item: item['facturado'],
        reverse=True
    )

    # Ordenar meses cronológicamente
    datos_mensuales = [
        {
            'mes': clave,
            **reporte_mensual[clave]
        }
        for clave in sorted(reporte_mensual.keys())
    ]

    # Datos para gráficos JavaScript
    grafico_maquinarias = [
        {
            'maquinaria': item['maquinaria'],
            'facturado': float(item['facturado']),
            'recaudado': float(item['recaudado'])
        }
        for item in datos_maquinarias
    ]

    grafico_mensual = [
        {
            'mes': item['mes'],
            'facturado': float(item['facturado']),
            'recaudado': float(item['recaudado'])
        }
        for item in datos_mensuales
    ]


    context = {
        'total_facturado': total_facturado,
        'total_recaudado': total_recaudado,
        'total_pendiente': total_pendiente,
        'total_vencido': total_vencido,
        'cantidad_pagados': cantidad_pagados,
        'cantidad_pendientes': cantidad_pendientes,
        'cantidad_vencidos': cantidad_vencidos,
        'registros': registros,
        'datos_maquinarias': datos_maquinarias,
        'datos_mensuales': datos_mensuales,
        'grafico_maquinarias': grafico_maquinarias,
        'grafico_mensual': grafico_mensual,
    }

    return render(
        request,
        'reportes_pagos.html',
        context
    )


# ==========================================
# REGISTRAR PAGO DE ARRIENDO
# ==========================================

@login_required
@require_POST
def registrar_pago(request, arriendo_id):

    with transaction.atomic():

        arriendo = get_object_or_404(
            Servicio.objects.select_for_update().select_related(
                'id_estadopago',
                'id_estadoServicio'
            ),
            pk=arriendo_id
        )

        estado_servicio = (
            arriendo.id_estadoServicio.nombre_estado
            .strip()
            .lower()
        )

        estado_pago_actual = (
            arriendo.id_estadopago.nombre_estado
            .strip()
            .lower()
        )

        # Evitar registrar pagos de arriendos cancelados.
        if estado_servicio == 'cancelado':
            messages.error(
                request,
                'No se puede registrar un pago de un arriendo cancelado.'
            )
            return redirect('reportes_pagos')

        # Evitar registrar el mismo pago dos veces.
        if estado_pago_actual == 'pagado':
            messages.warning(
                request,
                'Este arriendo ya se encuentra pagado.'
            )
            return redirect('reportes_pagos')

        # No registrar como pagado un arriendo sin monto.
        if arriendo.total_arriendo <= 0:
            messages.error(
                request,
                'No se puede registrar el pago porque el arriendo no tiene un monto válido.'
            )
            return redirect('reportes_pagos')

        # Buscar el estado Pagado existente.
        estado_pagado = EstadoPago.objects.filter(
            nombre_estado__iexact='Pagado'
        ).first()

        if estado_pagado is None:
            messages.error(
                request,
                'No existe el estado Pagado en la base de datos.'
            )
            return redirect('reportes_pagos')

        arriendo.id_estadopago = estado_pagado
        arriendo.fecha_pago = timezone.now()

        arriendo.save(
            update_fields=['id_estadopago', 'fecha_pago']
        )

    messages.success(
        request,
        f'El pago del arriendo #{arriendo.pk} se registró correctamente.'
    )

    return redirect('reportes_pagos')
