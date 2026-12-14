from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
import csv
from datetime import datetime, time, timedelta
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.urls import reverse
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.db.models import Q, Count, Sum
from django.db import transaction

from django.utils import timezone
from django.db.models import Exists, OuterRef

from django.shortcuts import get_object_or_404
from django.db.models.deletion import ProtectedError, RestrictedError
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_datetime
from .utils import actualizar_estados_arriendos
from .reportes_pdf import generar_pdf_cobranza

from collections import defaultdict
from decimal import Decimal

from .models import (
    EstadoServicio,
    EstadoPago,
    ClientePredio,
    Maquinaria,
    TipoMaquinaria,
    Servicio, Abono, TipoServicio, UnidadCobro,
    EstadoMaquina
)
from .forms import (
    CrearArriendoForm, CrearMaquinariaForm, RegistrarMaquinariaForm, ClientePredioForm,
    FiltrosCobranzaForm, RegistrarAbonoForm, TipoServicioForm, TipoMaquinariaForm, MantencionForm, FiltrosCobranzaSimpleForm
)


@login_required
def inicio(request):
    actualizados = actualizar_estados_arriendos()

    print(f"Servicios actualizados automáticamente: {actualizados}")

    ahora = timezone.now()

    pendientes = Servicio.objects.filter(
        id_estadoServicio__nombre_estado__iexact='Programado',
        fecha_inicio__lte=ahora
    ).filter(
        Q(fecha_termino__gt=ahora) |
        Q(fecha_termino__isnull=True)
    )

    print("Hora actual:", ahora)
    print("Servicios que cumplen las fechas:", pendientes.count())
    fecha_local = timezone.localdate(ahora)
    mes_actual = fecha_local.replace(day=1)
    mes_anterior = (mes_actual - timedelta(days=1)).replace(day=1)
    mes_siguiente = (mes_actual + timedelta(days=32)).replace(day=1)
    lunes = fecha_local - timedelta(days=fecha_local.weekday())

    def medianoche(fecha):
        return timezone.make_aware(datetime.combine(fecha, time.min))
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

    # Períodos contados por fecha de inicio, en la zona horaria local.
    arriendos = Servicio.objects.exclude(id_estadoServicio__nombre_estado__iexact='Cancelado')
    indicadores = arriendos.aggregate(
        arriendos_mes=Count('pk', filter=Q(
            fecha_inicio__gte=medianoche(mes_actual), fecha_inicio__lt=medianoche(mes_siguiente),
        )),
        arriendos_mes_anterior=Count('pk', filter=Q(
            fecha_inicio__gte=medianoche(mes_anterior), fecha_inicio__lt=medianoche(mes_actual),
        )),
        arriendos_semana=Count('pk', filter=Q(
            fecha_inicio__gte=medianoche(lunes), fecha_inicio__lt=medianoche(lunes + timedelta(days=7)),
        )),
    )
    uso_equipos = Maquinaria.objects.filter(maquina_activa=True).annotate(
        total_usos=Count('servicio', filter=Q(
            servicio__fecha_inicio__lte=ahora,
            servicio__id_estadoServicio__in=EstadoServicio.objects.exclude(nombre_estado__iexact='Cancelado'),
        ))
    )
    mas_usada = uso_equipos.filter(total_usos__gt=0).order_by('-total_usos', 'nombre_equipo', 'pk').first()
    menos_usada = uso_equipos.order_by('total_usos', 'nombre_equipo', 'pk').first()

    def mostrar_uso(equipo):
        return f'{equipo.nombre_equipo} ({equipo.total_usos})' if equipo else 'Sin registros'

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
    ).annotate(abonado=Sum('abonos__monto')).order_by('fecha_vencimiento_pago')

    alertas_impago = []
    monto_vencido_total = Decimal('0')
    for s in servicios_impagos:
        monto = s.total_arriendo - (s.abonado or 0)
        if monto <= 0:
            continue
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
        Q(h_trabajadas__gt=0)
        | Q(unidad_cobro=UnidadCobro.HORA, id_estadoServicio__nombre_estado__iexact='Finalizado'),
        fecha_vencimiento_pago__gte=ahora,
        fecha_vencimiento_pago__lte=limite_proximos,
        tarifa_aplicada__gt=0,
    ).select_related('id_estadoServicio').annotate(abonado=Sum('abonos__monto')).order_by('fecha_vencimiento_pago', 'pk')[:2]
    for cobro in cobros_por_vencer:
        cobro.saldo_pendiente = cobro.total_arriendo - (cobro.abonado or 0)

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
        **indicadores,
        'maquina_top': mostrar_uso(mas_usada),
        'maquina_menos_usada': mostrar_uso(menos_usada),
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

            arriendo.tarifa_aplicada = form.tarifa_a_aplicar
            arriendo.unidad_cobro = form.unidad_seleccionada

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

    estado_http = 409 if form.has_error('id_maquinaria', 'reserva_superpuesta') else 200
    return render(request, 'registrar_arriendo.html', {'form': form}, status=estado_http)

@login_required
def arriendos(request):

    actualizar_estados_arriendos()

    # Obtener parámetros del buscador
    busqueda = request.GET.get('buscar', '').strip()
    estado_id = request.GET.get('estado', '').strip()
    tipo_servicio = request.GET.get('tipo_servicio', '').strip()

    # Consulta principal
    lista_arriendos = Servicio.objects.select_related(
        'tipo_servicio',
        'id_clientepredio',
        'id_maquinaria',
        'id_estadoServicio',
        'id_estadopago'
    ).annotate(tiene_abonos=Exists(Abono.objects.filter(servicio_id=OuterRef('pk'))))

    # Indicadores generales, sin aplicar filtros
    total_arriendos = lista_arriendos.count()

    programados = lista_arriendos.filter(
        id_estadoServicio__nombre_estado__iexact='Programado'
    ).count()

    finalizados = lista_arriendos.filter(
        id_estadoServicio__nombre_estado__iexact='Finalizado'
    ).count()

    # INDICADORES KPI

    servicios = Servicio.objects.all()

    programados = servicios.filter(
        id_estadoServicio__nombre_estado__iexact='Programado'
    ).count()

    en_curso = servicios.filter(
        id_estadoServicio__nombre_estado__iexact='En curso'
    ).count()

    finalizados = servicios.filter(
        id_estadoServicio__nombre_estado__iexact='Finalizado'
    ).count()

    cancelados = servicios.filter(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    ).count()

    # Buscar por cliente, predio, maquinaria o tipo de servicio
    if busqueda:
        lista_arriendos = lista_arriendos.filter(
            Q(id_clientepredio__nombre__icontains=busqueda) |
            Q(id_clientepredio__apellido__icontains=busqueda) |
            Q(id_clientepredio__direccion_predio__icontains=busqueda) |
            Q(id_maquinaria__nombre_equipo__icontains=busqueda) |
            Q(id_maquinaria__patente__icontains=busqueda) |
            Q(tipo_servicio__nombre__icontains=busqueda)
        )

    # Filtrar por estado del servicio
    if estado_id.isdigit():
        lista_arriendos = lista_arriendos.filter(
            id_estadoServicio_id=int(estado_id)
        )

    if tipo_servicio == 'sin-clasificar':
        lista_arriendos = lista_arriendos.filter(tipo_servicio__isnull=True)
    elif tipo_servicio.isascii() and tipo_servicio.isdecimal() and len(tipo_servicio) <= 19:
        lista_arriendos = lista_arriendos.filter(tipo_servicio_id=int(tipo_servicio))

    pagina = Paginator(lista_arriendos.order_by('-fecha_inicio', '-pk'), 10).get_page(request.GET.get('pagina'))

    # Estados disponibles para el filtro
    estados = EstadoServicio.objects.all().order_by('nombre_estado')

    contexto = {
        'arriendos': pagina,
        'pagina': pagina,
        'estados': estados,
        'busqueda': busqueda,
        'estado_seleccionado': estado_id,
        'tipos_servicio': TipoServicio.objects.all(),
        'tipo_servicio_seleccionado': tipo_servicio,
        'total_arriendos': total_arriendos,
        'programados': programados,
        'finalizados': finalizados,
        'total_filtrados': pagina.paginator.count,
        'programados': programados,
        'en_curso': en_curso,
        'finalizados': finalizados,
        'cancelados': cancelados,
    }

    return render(request, 'arriendos.html', contexto)

@login_required
@transaction.atomic
def editar_arriendo(request, arriendo_id):
    arriendos = Servicio.objects.select_for_update() if request.method == 'POST' else Servicio.objects
    arriendo = get_object_or_404(arriendos, pk=arriendo_id)

    # Evitar modificaciones en servicios finalizados o cancelados.
    if arriendo.id_estadoServicio.nombre_estado.lower() in [
        'finalizado', 'cancelado'
    ]:
        messages.error(
            request,
            'No se puede editar un arriendo finalizado o cancelado.'
        )
        return redirect('arriendos')

    if request.method == 'POST':
        form = CrearArriendoForm(request.POST, instance=arriendo)

        if form.is_valid():
            cambia_cobro = (
                {'id_maquinaria', 'h_trabajadas', 'unidad_cobro'}.intersection(form.changed_data)
            )
            tiene_pago = arriendo.id_estadopago.nombre_estado.strip().lower() == 'pagado' or arriendo.abonos.exists()
            if cambia_cobro and tiene_pago:
                form.add_error(None, 'La maquinaria, la cantidad y la modalidad de cobro quedan fijas después de registrar un pago.')
            else:
                arriendo_editado = form.save(commit=False)
                arriendo_editado.tarifa_aplicada = form.tarifa_a_aplicar
                arriendo_editado.unidad_cobro = form.unidad_seleccionada
                arriendo_editado.fecha_vencimiento_pago = arriendo_editado.fecha_inicio + timedelta(days=30)
                arriendo_editado.save()
                messages.success(request, 'El arriendo se actualizó correctamente.')
                return redirect('calendario_arriendos')
    else:
        form = CrearArriendoForm(instance=arriendo)

    estado_http = 409 if form.has_error('id_maquinaria', 'reserva_superpuesta') else 200
    return render(request, 'editar_arriendo.html', {
        'form': form,
        'arriendo': arriendo
    }, status=estado_http)

@login_required
@require_POST
@transaction.atomic
def eliminar_arriendo(request, arriendo_id):
    arriendo = get_object_or_404(Servicio.objects.select_for_update(), pk=arriendo_id)

    estado_servicio = arriendo.id_estadoServicio.nombre_estado.lower()
    estado_pago = arriendo.id_estadopago.nombre_estado.lower()

    if estado_servicio != 'programado':
        messages.error(
            request,
            'Solo se pueden eliminar arriendos programados.'
        )
        return redirect('arriendos')

    if estado_pago != 'pendiente' or arriendo.abonos.exists():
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
                'tarifa_hectarea': maquinaria.tarifa_hectarea,
                'tarifa_hora': maquinaria.tarifa_hora,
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
    ).annotate(tiene_abonos=Exists(Abono.objects.filter(servicio_id=OuterRef('pk'))))

    eventos = []

    colores = {
        'programado': '#2563eb',
        'en curso': '#d97706',
        'finalizado': '#15803d',
        'cancelado': '#64748b'
    }

    ahora = timezone.now()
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
                'pago': reserva.estado_cobro,
                'cantidad': (
                    round(reserva.cantidad_cobrable, 4) if reserva.cantidad_cobrable is not None else None
                ),
                'unidad': reserva.unidad_cobro,
                'tarifa': reserva.tarifa_aplicada,
                'total': float(reserva.total_arriendo),
                'cobro_sin_finalizar': reserva.cobro_por_hora and reserva.cantidad_cobrable is None,
                'puede_finalizar_horario': (
                    reserva.cobro_por_hora and estado.strip().lower() == 'programado' and reserva.fecha_inicio < ahora
                ),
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

        ahora = timezone.now()
        cierre_horario = (
            accion == 'finalizar' and arriendo.cobro_por_hora
            and estado_actual == 'programado' and arriendo.fecha_inicio < ahora
        )
        if estado_actual != estado_requerido and not cierre_horario:
            return JsonResponse({
                'error': 'El cambio de estado no está permitido.'
            }, status=400)

        # Validar cancelación
        if accion == 'cancelar':

            estado_pago = (
                arriendo.id_estadopago.nombre_estado
                .strip().lower()
            )

            if estado_pago != 'pendiente' or arriendo.abonos.exists():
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
            if arriendo.cobro_por_hora and ahora <= arriendo.fecha_inicio:
                return JsonResponse({'error': 'El término debe ser posterior al inicio.'}, status=400)
            arriendo.fecha_termino = ahora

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
    pagina = Paginator(maquinas.order_by('nombre_equipo', 'pk'), 15).get_page(request.GET.get('pagina'))

    # Indicadores generales (sin aplicar filtros)
    total_maquinas = Maquinaria.objects.count()

    en_faena = Maquinaria.objects.filter(Exists(arriendos_vigentes)).count()
    disponibles = Maquinaria.objects.filter(
        maquina_activa=True, id_estadomaquina__nombre_estado__iexact='Operativa',
    ).exclude(Exists(arriendos_vigentes)).count()
    no_disponibles = total_maquinas - disponibles - en_faena

    # Obtener los tipos de maquinaria
    tipos = TipoMaquinaria.objects.all().order_by(
        'nombre_tipo'
    )

    estados_maquina = EstadoMaquina.objects.all().order_by(
    'nombre_estado'
    )

    contexto = {
        'maquinas': pagina,
        'pagina': pagina,
        'en_faena': en_faena,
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
        Maquinaria.objects.select_related('id_tipomaquina', 'id_estadomaquina'), pk=maquina_id,
    )
    historial = Servicio.objects.filter(id_maquinaria=maquina).select_related(
        'id_clientepredio', 'id_estadoServicio', 'tipo_servicio',
    ).order_by('-fecha_inicio', '-pk')
    pagina = Paginator(historial, 15).get_page(request.GET.get('pagina'))
    return render(request, 'detalle_maquina.html', {
        'maquina': maquina, 'pagina': pagina, 'ultima_mantencion': maquina.mantenciones.first(),
    })


@login_required
def mantenciones_maquina(request, maquina_id):
    maquina = get_object_or_404(Maquinaria, pk=maquina_id)
    formulario = MantencionForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        mantencion = formulario.save(commit=False)
        mantencion.maquinaria = maquina
        mantencion.registrada_por = request.user
        mantencion.save()
        messages.success(request, 'Mantención registrada.')
        return redirect('mantenciones_maquina', maquina_id=maquina.pk)

    historial = maquina.mantenciones.select_related('registrada_por')
    pagina = Paginator(historial, 15).get_page(request.GET.get('pagina'))
    total = historial.aggregate(total=Sum('costo'))['total'] or 0
    return render(request, 'mantenciones_maquina.html', {
        'maquina': maquina, 'form': formulario, 'pagina': pagina, 'total_mantenciones': total,
    })


@login_required
def foto_maquina(request, maquina_id):
    maquina = get_object_or_404(Maquinaria, pk=maquina_id)
    if not maquina.foto:
        raise Http404
    try:
        archivo = maquina.foto.open('rb')
    except FileNotFoundError as exc:
        raise Http404 from exc
    cabecera = archivo.read(12)
    archivo.seek(0)
    if cabecera.startswith(b'\xff\xd8\xff'):
        contenido = 'image/jpeg'
    elif cabecera.startswith(b'\x89PNG\r\n\x1a\n'):
        contenido = 'image/png'
    elif cabecera[:4] == b'RIFF' and cabecera[8:12] == b'WEBP':
        contenido = 'image/webp'
    else:
        archivo.close()
        raise Http404
    respuesta = FileResponse(archivo, content_type=contenido)
    respuesta['X-Content-Type-Options'] = 'nosniff'
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta


@login_required
def guardar_maquina(request, maquina_id=None):
    maquina = get_object_or_404(Maquinaria, pk=maquina_id) if maquina_id is not None else None
    clase_formulario = CrearMaquinariaForm if maquina else RegistrarMaquinariaForm
    datos = request.POST if request.method == 'POST' else None
    fotos = request.FILES if request.method == 'POST' else None
    inicial = {'id_tipomaquina': request.GET.get('tipo')} if maquina is None else None
    form = clase_formulario(datos, fotos, instance=maquina, initial=inicial)

    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            equipo = form.save(commit=False)
            if maquina is None and equipo.id_estadomaquina_id is None:
                estado = EstadoMaquina.objects.filter(nombre_estado__iexact='Operativa').first()
                equipo.id_estadomaquina = estado or EstadoMaquina.objects.create(nombre_estado='Operativa')
            equipo.save()
        mensaje = 'actualizó' if maquina else 'registró'
        messages.success(request, f'La maquinaria se {mensaje} correctamente.')
        return redirect('maquinarias')

    return render(request, 'editar_maquina.html', {'form': form, 'maquina': maquina})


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

    except (ProtectedError, RestrictedError):

        messages.error(
            request,
            'No se puede eliminar esta maquinaria porque tiene '
            'arriendos o mantenciones registradas. Puedes desactivarla para '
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

    arriendos_activos_subquery = Servicio.objects.filter(
        id_clientepredio=OuterRef('pk')
    ).filter(
        Q(id_estadoServicio__nombre_estado__iexact='Programado') |
        Q(id_estadoServicio__nombre_estado__iexact='En curso')
    )

    lista_clientes = lista_clientes.annotate(
        tiene_arriendo_activo=Exists(arriendos_activos_subquery)
    )

    clientes_con_arriendos = ClientePredio.objects.filter(Exists(
        Servicio.objects.filter(id_clientepredio=OuterRef('pk')).exclude(
            id_estadoServicio__nombre_estado__iexact='Cancelado'
        )
    )).count()
    pagina = Paginator(lista_clientes.order_by('-activo', 'nombre', 'apellido', 'pk'), 15).get_page(
        request.GET.get('pagina')
    )

    return render(request, 'clientes.html', {
        'clientes': pagina,
        'pagina': pagina,
        'clientes_con_arriendos': clientes_con_arriendos,
        'busqueda': busqueda,
        'total_clientes': total_clientes,
        'total_filtrados': pagina.paginator.count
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

    if cliente.activo:
        activos = Servicio.objects.filter(
            id_clientepredio=cliente
        ).filter(
            Q(id_estadoServicio__nombre_estado__iexact='Programado') |
            Q(id_estadoServicio__nombre_estado__iexact='En curso')
        ).count()

        if activos:
            messages.error(
                request,
                f'No se puede deshabilitar a {cliente.nombre} {cliente.apellido} porque tiene {activos} arriendo(s) programado(s) o en curso.'
            )
            return redirect('clientes')

    cliente.activo = not cliente.activo
    cliente.save(update_fields=['activo'])

    if cliente.activo:
        messages.success(
            request,
            f'El cliente {cliente.nombre} {cliente.apellido} fue habilitado nuevamente.'
        )
    else:
        messages.success(
            request,
            f'El cliente {cliente.nombre} {cliente.apellido} fue deshabilitado. Su historial de arriendos se mantiene intacto.'
        )

    return redirect('clientes')


def registros_cobranza(filtros):

    servicios = Servicio.objects.exclude(
        id_estadoServicio__nombre_estado__iexact='Cancelado'
    ).select_related(
        'id_clientepredio',
        'id_maquinaria',
        'id_maquinaria__id_tipomaquina',
        'id_estadopago',
        'id_estadoServicio',
        'tipo_servicio',
    )

    # ==========================================
    # BÚSQUEDA GENERAL
    # ==========================================

    if buscar := filtros.get('buscar'):

        servicios = servicios.filter(
            Q(id_clientepredio__nombre__icontains=buscar)
            | Q(id_clientepredio__apellido__icontains=buscar)
            | Q(id_clientepredio__direccion_predio__icontains=buscar)
            | Q(id_maquinaria__nombre_equipo__icontains=buscar)
            | Q(id_maquinaria__patente__icontains=buscar)
            | Q(tipo_servicio__nombre__icontains=buscar)
        )

    # ==========================================
    # FILTROS DE FECHAS
    # ==========================================

    campos_fecha = {
        'inicio': 'fecha_inicio',
        'termino': 'fecha_termino',
        'vencimiento': 'fecha_vencimiento_pago',
        'pago': 'fecha_pago',
    }

    campo_fecha = campos_fecha.get(
        filtros.get('tipo_fecha'),
        'fecha_inicio'
    )

    if desde := filtros.get('desde'):

        inicio = timezone.make_aware(
            datetime.combine(desde, time.min)
        )

        servicios = servicios.filter(
            **{f'{campo_fecha}__gte': inicio}
        )

    if hasta := filtros.get('hasta'):

        fin = timezone.make_aware(
            datetime.combine(hasta, time.max)
        )

        servicios = servicios.filter(
            **{f'{campo_fecha}__lte': fin}
        )

    # ==========================================
    # CLIENTE
    # ==========================================

    if cliente := filtros.get('cliente'):

        servicios = servicios.filter(
            id_clientepredio=cliente
        )

    # ==========================================
    # MAQUINARIA
    # ==========================================

    if maquinaria := filtros.get('maquinaria'):

        servicios = servicios.filter(
            id_maquinaria=maquinaria
        )

    if tipo_maquinaria := filtros.get('tipo_maquinaria'):

        servicios = servicios.filter(
            id_maquinaria__id_tipomaquina=tipo_maquinaria
        )

    # ==========================================
    # TIPO Y ESTADO DEL SERVICIO
    # ==========================================

    if tipo_servicio := filtros.get('tipo_servicio'):

        servicios = servicios.filter(
            tipo_servicio=tipo_servicio
        )

    if estado_servicio := filtros.get('estado_servicio'):

        servicios = servicios.filter(
            id_estadoServicio=estado_servicio
        )

    # ==========================================
    # CALCULAR INFORMACIÓN FINANCIERA
    # ==========================================

    ahora = timezone.now()

    registros = []

    servicios = servicios.annotate(
        abonado=Sum('abonos__monto')
    ).order_by('-fecha_inicio', '-pk')

    for servicio in servicios:

        # Modalidad de cobro
        unidad = filtros.get('unidad')

        if unidad == 'hora' and not servicio.cobro_por_hora:
            continue

        if unidad == 'hectarea' and servicio.cobro_por_hora:
            continue

        # Montos del servicio
        monto = servicio.total_arriendo

        pagado = (
            servicio.id_estadopago.nombre_estado
            .strip().lower() == 'pagado'
        )

        recibido = (
            monto if pagado
            else servicio.abonado or Decimal('0')
        )

        saldo = monto - recibido

        vencimiento = servicio.fecha_vencimiento_pago

        # ======================================
        # DETERMINAR ESTADO DEL PAGO
        # ======================================

        if pagado:

            estado = 'Pagado'

        elif (
            servicio.cobro_por_hora
            and servicio.cantidad_cobrable is None
        ):

            estado = 'Sin finalizar'

        elif saldo > 0 and vencimiento and vencimiento < ahora:

            estado = 'Vencido'

        elif recibido > 0:

            estado = 'Parcial'

        else:

            estado = 'Pendiente'

        # ======================================
        # FILTRO POR ESTADO DEL PAGO
        # ======================================

        if filtros.get('estado') and estado != filtros['estado']:
            continue

        # ======================================
        # FILTROS POR MONTOS
        # ======================================

        monto_minimo = filtros.get('monto_minimo')
        monto_maximo = filtros.get('monto_maximo')
        saldo_minimo = filtros.get('saldo_minimo')

        if monto_minimo is not None and monto < monto_minimo:
            continue

        if monto_maximo is not None and monto > monto_maximo:
            continue

        if saldo_minimo is not None and saldo < saldo_minimo:
            continue

        # ======================================
        # CONSTRUIR REGISTRO
        # ======================================

        registros.append({
            'id': servicio.pk,

            'cliente': str(servicio.id_clientepredio),

            'predio': (
                servicio.id_clientepredio.direccion_predio
            ),

            'maquinaria': servicio.id_maquinaria.nombre_equipo,

            'maquinaria_id': servicio.id_maquinaria_id,

            'tipo_maquinaria': (
                servicio.id_maquinaria.id_tipomaquina.nombre_tipo
            ),

            'patente': (
                servicio.id_maquinaria.patente or 'Sin patente'
            ),

            'tipo': str(
                servicio.tipo_servicio or 'Sin clasificar'
            ),

            'unidad': servicio.get_unidad_cobro_display(),

            'cantidad': servicio.cantidad_cobrable,

            'tarifa': servicio.tarifa_aplicada,

            'fecha_inicio': servicio.fecha_inicio,

            'fecha_termino': servicio.fecha_termino,

            'fecha_vencimiento': vencimiento,

            'fecha_pago': servicio.fecha_pago,

            'estado_servicio': (
                servicio.id_estadoServicio.nombre_estado
            ),

            'monto': monto,

            'recibido': recibido,

            'saldo': saldo,

            'estado': estado,

            'pagado': pagado,
        })

    # ==========================================
    # ORDENAMIENTO
    # ==========================================

    ordenar = filtros.get('ordenar', 'recientes')

    if ordenar == 'antiguos':

        registros.sort(
            key=lambda fila: fila['fecha_inicio']
        )

    elif ordenar == 'monto_mayor':

        registros.sort(
            key=lambda fila: fila['monto'],
            reverse=True
        )

    elif ordenar == 'monto_menor':

        registros.sort(
            key=lambda fila: fila['monto']
        )

    elif ordenar == 'saldo_mayor':

        registros.sort(
            key=lambda fila: fila['saldo'],
            reverse=True
        )

    elif ordenar == 'cliente':

        registros.sort(
            key=lambda fila: fila['cliente'].casefold()
        )

    elif ordenar == 'maquinaria':

        registros.sort(
            key=lambda fila: fila['maquinaria'].casefold()
        )

    return registros

def resumir_cobranza(registros):
    por_maquina = {}
    por_mes = {}
    for fila in registros:
        mes = timezone.localtime(fila['fecha_inicio']).strftime('%Y-%m')
        maquina = por_maquina.setdefault(fila['maquinaria_id'], {
            'maquinaria': fila['maquinaria'], 'facturado': 0,
            'recaudado': 0, 'pendiente': 0, 'cantidad': 0,
        })
        periodo = por_mes.setdefault(mes, {
            'mes': mes, 'facturado': 0, 'recaudado': 0, 'pendiente': 0, 'cantidad': 0,
        })
        for grupo in (maquina, periodo):
            grupo['facturado'] += fila['monto']
            grupo['recaudado'] += fila['recibido']
            grupo['pendiente'] += fila['saldo']
            grupo['cantidad'] += 1
    return sorted(
        por_maquina.values(), key=lambda fila: fila['facturado'], reverse=True,
    ), [por_mes[mes] for mes in sorted(por_mes)]


def exportar_cobranza(registros, formato):
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="sgam-{formato}.csv"'
    respuesta.write('\ufeff')
    escritor = csv.writer(respuesta, delimiter=';')

    def texto_celda(texto):
        # Evita que Excel interprete texto ingresado por usuarios como fórmulas.
        if texto.lstrip().startswith(('=', '+', '-', '@')) or texto.startswith(('\t', '\r', '\n')):
            return "'" + texto
        return texto

    if formato == 'detalle':
        escritor.writerow([
            'Arriendo', 'Cliente', 'Maquinaria', 'Tipo de servicio', 'Inicio',
            'Vencimiento', 'Monto', 'Recibido', 'Saldo', 'Estado', 'Unidad de cobro',
        ])
        for fila in registros:
            fechas = [
                timezone.localtime(fila[campo]).date().isoformat() if fila[campo] else ''
                for campo in ('fecha_inicio', 'fecha_vencimiento')
            ]
            escritor.writerow([
                fila['id'], texto_celda(fila['cliente']), texto_celda(fila['maquinaria']),
                texto_celda(fila['tipo']), *fechas, fila['monto'], fila['recibido'],
                fila['saldo'], fila['estado'], fila['unidad'],
            ])
    else:
        maquinas, meses = resumir_cobranza(registros)
        clave, filas = ('maquinaria', maquinas) if formato == 'maquinaria' else ('mes', meses)
        escritor.writerow([clave.title(), 'Arriendos', 'Facturado', 'Recaudado', 'Pendiente'])
        for fila in filas:
            escritor.writerow([texto_celda(fila[clave]), fila['cantidad'], fila['facturado'],
                               fila['recaudado'], fila['pendiente']])
    return respuesta

@login_required
def analisis_financiero(request):

    filtros = FiltrosCobranzaForm(request.GET)

    registros = (
        list(registros_cobranza(filtros.cleaned_data))
        if filtros.is_valid() else []
    )

    # RESÚMENES FINANCIEROS

    maquinas, meses = resumir_cobranza(registros)

    total_facturado = sum(
        fila['monto'] for fila in registros
    )

    total_recaudado = sum(
        fila['recibido'] for fila in registros
    )

    total_pendiente = sum(
        fila['saldo'] for fila in registros
    )

    total_vencido = sum(
        fila['saldo'] for fila in registros
        if fila['estado'] == 'Vencido'
    )

    # EFICIENCIA DE COBRANZA

    eficiencia_cobranza = (
        round(total_recaudado / total_facturado * 100, 2)
        if total_facturado > 0 else 0
    )

    # DISTRIBUCIÓN DE ESTADOS DE PAGO

    estados_pago = {
        'Pagado': 0,
        'Parcial': 0,
        'Pendiente': 0,
        'Vencido': 0,
        'Sin finalizar': 0,
    }

    for fila in registros:

        estado = fila['estado']

        if estado in estados_pago:
            estados_pago[estado] += 1

    contexto = {
        'filtros': filtros,

        'total_facturado': total_facturado,
        'total_recaudado': total_recaudado,
        'total_pendiente': total_pendiente,
        'total_vencido': total_vencido,

        'eficiencia_cobranza': eficiencia_cobranza,
        'total_registros': len(registros),

        'datos_maquinarias': maquinas,
        'datos_mensuales': meses,

        'grafico_maquinarias': [
            {
                'maquinaria': fila['maquinaria'],
                'facturado': float(fila['facturado']),
                'recaudado': float(fila['recaudado']),
            }
            for fila in maquinas
        ],

        'grafico_mensual': [
            {
                'mes': fila['mes'],
                'facturado': float(fila['facturado']),
                'recaudado': float(fila['recaudado']),
            }
            for fila in meses
        ],

        'grafico_estados_pago': [
            {
                'estado': estado,
                'cantidad': cantidad,
            }
            for estado, cantidad in estados_pago.items()
        ],
    }

    return render(
        request,
        'analisis_financiero.html',
        contexto
    )

@login_required
def reportes_pagos(request, cobranza=False):

    if cobranza:
        filtros = FiltrosCobranzaSimpleForm(request.GET)
    else:
        filtros = FiltrosCobranzaForm(request.GET)
    
    validos = filtros.is_valid()

    registros = (
        list(registros_cobranza(filtros.cleaned_data))
        if validos else []
    )

    # EXPORTACIÓN DE REPORTES

    formato = request.GET.get('exportar')

    if not cobranza and validos:

        if formato == 'pdf':

            pdf = generar_pdf_cobranza(
                registros,
                filtros.cleaned_data
            )

            return FileResponse(
                pdf,
                as_attachment=True,
                filename='sgam-reporte-financiero.pdf'
            )

        if formato in {'detalle', 'maquinaria', 'mensual'}:

            return exportar_cobranza(registros, formato)


    # PAGINACIÓN

    if cobranza:
        por_pagina = 10
    else:
        por_pagina = (
            int(filtros.cleaned_data.get('por_pagina') or 10)
            if validos else 10
        )

    pagina = Paginator(
        registros,
        por_pagina
    ).get_page(request.GET.get('pagina'))


    # HISTORIAL DE ABONOS

    if cobranza:

        abonos_por_servicio = defaultdict(list)

        ids = [fila['id'] for fila in pagina]

        for abono in Abono.objects.filter(
            servicio_id__in=ids
        ).select_related('registrado_por'):

            abonos_por_servicio[abono.servicio_id].append(abono)

        for fila in pagina:

            fila['abonos'] = abonos_por_servicio[fila['id']]
            fila['referencia'] = uuid4()


    # INDICADORES FINANCIEROS

    vencidos = [
        fila for fila in registros
        if fila['estado'] == 'Vencido'
    ]

    cantidad_pagados = sum(
        fila['pagado'] for fila in registros
    )

    cantidad_parciales = sum(
        fila['estado'] == 'Parcial' for fila in registros
    )

    cantidad_pendientes = sum(
        fila['estado'] == 'Pendiente' for fila in registros
    )

    contexto = {
        'cobranza': cobranza,
        'filtros': filtros,
        'pagina': pagina,
        'registros': pagina,

        'total_registros': len(registros),

        'total_facturado': sum(
            fila['monto'] for fila in registros
        ),

        'total_recaudado': sum(
            fila['recibido'] for fila in registros
        ),

        'total_pendiente': sum(
            fila['saldo'] for fila in registros
        ),

        'total_vencido': sum(
            fila['saldo'] for fila in vencidos
        ),

        'cantidad_pagados': cantidad_pagados,
        'cantidad_parciales': cantidad_parciales,
        'cantidad_pendientes': cantidad_pendientes,
        'cantidad_vencidos': len(vencidos),
    }

    return render(
        request,
        'reportes_pagos.html',
        contexto
    )

@login_required
@require_POST
@transaction.atomic
def registrar_pago(request, arriendo_id):
    formulario = RegistrarAbonoForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, 'Ingresa un monto positivo con hasta dos decimales y vuelve a intentar.')
        return redirect('cobranza')

    arriendo = get_object_or_404(Servicio.objects.select_for_update(), pk=arriendo_id)
    monto = formulario.cleaned_data['monto']
    referencia = formulario.cleaned_data['referencia']
    previo = Abono.objects.filter(referencia=referencia).first()
    if previo:
        if previo.servicio_id == arriendo.pk and previo.monto == monto:
            messages.info(request, 'Este pago ya se registró.')
        else:
            messages.error(request, 'Abre de nuevo el formulario para registrar el pago.')
        return redirect('cobranza')

    if arriendo.id_estadoServicio.nombre_estado.strip().lower() == 'cancelado':
        messages.error(request, 'No se puede registrar un pago de un arriendo cancelado.')
        return redirect('cobranza')
    if arriendo.id_estadopago.nombre_estado.strip().lower() == 'pagado':
        messages.warning(request, 'Este arriendo ya se encuentra pagado.')
        return redirect('cobranza')

    recibido = arriendo.abonos.aggregate(total=Sum('monto'))['total'] or 0
    saldo = arriendo.total_arriendo - recibido
    if monto > saldo:
        messages.error(request, 'El monto supera el saldo pendiente del arriendo.')
        return redirect('cobranza')

    abono, creado = Abono.objects.get_or_create(
        referencia=referencia,
        defaults={'servicio': arriendo, 'monto': monto, 'registrado_por': request.user},
    )
    if not creado:
        messages.error(request, 'Abre de nuevo el formulario para registrar el pago.')
        return redirect('cobranza')

    if monto == saldo:
        estado = EstadoPago.objects.filter(nombre_estado__iexact='Pagado').first()
        if estado is None:
            estado = EstadoPago.objects.create(nombre_estado='Pagado')
        arriendo.id_estadopago = estado
        arriendo.fecha_pago = abono.registrado_en
        arriendo.save(update_fields=['id_estadopago', 'fecha_pago'])
        messages.success(request, f'Pago completo registrado para el arriendo #{arriendo.pk}.')
    else:
        messages.success(request, f'Abono registrado para el arriendo #{arriendo.pk}.')
    return redirect('cobranza')


@login_required
def catalogo_servicios(request):

    permisos = [
        'app.view_tiposervicio',
        'app.add_tiposervicio',
        'app.change_tiposervicio'
    ]

    if not request.user.is_staff or not any(
        request.user.has_perm(permiso) for permiso in permisos
    ):
        raise PermissionDenied

    tipos = TipoServicio.objects.prefetch_related(
        'tipos_maquinaria'
    ).order_by('nombre', 'pk')

    # INDICADORES KPI
    total_tipos = tipos.count()

    tipos_activos = tipos.filter(activo=True).count()

    tipos_inactivos = tipos.filter(activo=False).count()

    mas_utilizado = (
        Servicio.objects
        .filter(tipo_servicio__isnull=False)
        .exclude(
            id_estadoServicio__nombre_estado__iexact='Cancelado'
        )
        .values('tipo_servicio__nombre')
        .annotate(cantidad=Count('pk'))
        .order_by('-cantidad', 'tipo_servicio__nombre')
        .first()
    )

    pagina = Paginator(tipos, 15).get_page(
        request.GET.get('pagina')
    )

    contexto = {
        'pagina': pagina,
        'total_tipos': total_tipos,
        'tipos_activos': tipos_activos,
        'tipos_inactivos': tipos_inactivos,
        'servicio_mas_utilizado': (
            mas_utilizado['tipo_servicio__nombre']
            if mas_utilizado else 'Sin registros'
        ),
        'cantidad_servicio_mas_utilizado': (
            mas_utilizado['cantidad'] if mas_utilizado else 0
        ),
    }

    return render(
        request,
        'catalogo_servicios.html',
        contexto
    )


@login_required
def guardar_tipo_servicio(request, tipo_id=None):
    accion = 'add' if tipo_id is None else 'change'
    if not request.user.is_staff or not request.user.has_perm(f'app.{accion}_tiposervicio'):
        raise PermissionDenied
    tipo = get_object_or_404(TipoServicio, pk=tipo_id) if tipo_id is not None else None
    formulario = TipoServicioForm(
        request.POST if request.method == 'POST' else None, instance=tipo,
        initial={'activo': True} if tipo is None else None,
    )
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Tipo de servicio guardado.')
        return redirect('catalogo_servicios')
    return render(request, 'form_tipo_servicio.html', {'form': formulario, 'tipo': tipo})


@login_required
def tipos_maquinaria(request):

    tipos = TipoMaquinaria.objects.order_by(
        'nombre_tipo', 'pk'
    )

    # INDICADORES KPI
    total_tipos = tipos.count()

    distribucion = (
        Maquinaria.objects
        .values(
            'id_tipomaquina_id',
            'id_tipomaquina__nombre_tipo'
        )
        .annotate(cantidad=Count('pk'))
        .order_by(
            '-cantidad',
            'id_tipomaquina__nombre_tipo'
        )
    )

    tipos_en_uso = distribucion.count()

    tipos_sin_equipos = total_tipos - tipos_en_uso

    categoria_predominante = distribucion.first()

    pagina = Paginator(tipos, 15).get_page(
        request.GET.get('pagina')
    )

    contexto = {
        'pagina': pagina,
        'total_tipos': total_tipos,
        'tipos_en_uso': tipos_en_uso,
        'tipos_sin_equipos': tipos_sin_equipos,
        'categoria_predominante': (
            categoria_predominante['id_tipomaquina__nombre_tipo']
            if categoria_predominante else 'Sin registros'
        ),
        'cantidad_categoria_predominante': (
            categoria_predominante['cantidad']
            if categoria_predominante else 0
        ),
    }

    return render(
        request,
        'tipos_maquinaria.html',
        contexto
    )


@login_required
def registrar_tipo_maquinaria(request):
    desde_registro = request.GET.get('origen') == 'registro'
    formulario = TipoMaquinariaForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        tipo = formulario.save()
        messages.success(request, 'Tipo de maquinaria registrado.')
        if desde_registro:
            return redirect(f"{reverse('registrar_maquina')}?tipo={tipo.pk}")
        return redirect('tipos_maquinaria')
    return render(request, 'form_tipo_maquinaria.html', {
        'form': formulario, 'desde_registro': desde_registro, 'tipo': None,
    })


@login_required
def editar_tipo_maquinaria(request, tipo_id):
    tipo = get_object_or_404(TipoMaquinaria, pk=tipo_id)
    formulario = TipoMaquinariaForm(
        request.POST if request.method == 'POST' else None,
        instance=tipo,
    )
    if request.method == 'POST' and formulario.is_valid():
        formulario.save()
        messages.success(request, 'Tipo de maquinaria actualizado.')
        return redirect('tipos_maquinaria')
    return render(request, 'form_tipo_maquinaria.html', {
        'form': formulario, 'desde_registro': False, 'tipo': tipo,
    })
