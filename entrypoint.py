import os
import sys

import django


HISTORICAL_USERS = ('encargado_fundo', 'sgam_demo_historial')

CLIENTES_NATURALES = {
    'Demo 1': {
        'nombre': 'Carlos',
        'apellido': 'Muñoz',
        'correo': 'cmunoz@agrovalle.cl',
        'telefono': '+56984123015',
        'direccion_predio': 'Parcela 14, Camino a San Carlos',
    },
    'Demo 2': {
        'nombre': 'Patricia',
        'apellido': 'Rojas',
        'correo': 'patricia.rojas@prediosur.cl',
        'telefono': '+56973254108',
        'direccion_predio': 'Fundo El Roble, Sector Norte',
    },
    'Demo 3': {
        'nombre': 'Jorge',
        'apellido': 'Valenzuela',
        'correo': 'jvalenzuela@campoalto.cl',
        'telefono': '+56991562840',
        'direccion_predio': 'Hijuela 3, Camino Los Boldos',
    },
    'Demo 4': {
        'nombre': 'María José',
        'apellido': 'Contreras',
        'correo': 'mj.contreras@agricolacentral.cl',
        'telefono': '+56962481935',
        'direccion_predio': 'Predio Santa Elena, Km 8',
    },
    'Demo 5': {
        'nombre': 'Luis Alberto',
        'apellido': 'Sepúlveda',
        'correo': 'lsepulveda@fincasur.cl',
        'telefono': '+56988340712',
        'direccion_predio': 'Parcela 7, Sector Las Lomas',
    },
    'Demo 6': {
        'nombre': 'Claudia',
        'apellido': 'Fuentes',
        'correo': 'cfuentes@valleverde.cl',
        'telefono': '+56975619204',
        'direccion_predio': 'Fundo La Esperanza, Camino Viejo',
    },
}

MAQUINARIA_NATURAL = {
    'Equipo demo 1': ('Tractor John Deere 5075E', 'KJPL48'),
    'Equipo demo 2': ('Sembradora Baldan SPD 2200', None),
    'Equipo demo 3': ('Cosechadora New Holland TC5.90', 'LWRT62'),
    'Equipo demo 4': ('Retroexcavadora JCB 3CX', 'MNBV35'),
    'Equipo demo 5': ('Tractor Massey Ferguson 290', 'HGDF19'),
}

MANTENCIONES_NATURALES = {
    'Mantencion de demostracion 1': 'Cambio de aceite, filtro de motor y revisión del sistema hidráulico',
    'Mantencion de demostracion 2': 'Revisión de mangueras hidráulicas, cambio de sellos y engrase general',
}

SERVICIOS_FECHAS_NATURALES = {
    1: {
        'fecha_inicio': '2026-12-03T11:30:00Z',
        'fecha_termino': '2026-12-03T16:00:00Z',
        'fecha_pago': '2026-12-04T15:00:00Z',
        'fecha_vencimiento_pago': '2026-12-10T20:00:00Z',
    },
    2: {
        'fecha_inicio': '2026-12-07T12:00:00Z',
        'fecha_termino': '2026-12-07T18:00:00Z',
        'fecha_vencimiento_pago': '2026-12-15T20:00:00Z',
    },
    3: {
        'fecha_inicio': '2026-12-09T11:30:00Z',
        'fecha_termino': '2026-12-09T15:00:00Z',
        'fecha_vencimiento_pago': '2026-12-17T20:00:00Z',
    },
    4: {
        'fecha_inicio': '2026-12-11T12:00:00Z',
        'fecha_termino': '2026-12-11T17:00:00Z',
        'h_trabajadas': '5.00',
        'id_estadoServicio_id': 3,
        'fecha_vencimiento_pago': '2026-12-18T20:00:00Z',
    },
    5: {
        'fecha_inicio': '2026-12-15T11:30:00Z',
        'fecha_termino': '2026-12-15T16:30:00Z',
        'h_trabajadas': '5.00',
        'id_estadoServicio_id': 1,
    },
    6: {
        'fecha_inicio': '2026-12-10T13:00:00Z',
        'fecha_termino': '2026-12-10T17:00:00Z',
        'id_estadoServicio_id': 4,
    },
    7: {
        'fecha_inicio': '2026-12-17T12:00:00Z',
        'fecha_termino': '2026-12-17T17:00:00Z',
        'id_estadoServicio_id': 1,
    },
    8: {
        'fecha_inicio': '2026-12-01T12:00:00Z',
        'fecha_termino': '2026-12-01T16:00:00Z',
        'fecha_pago': '2026-12-02T15:00:00Z',
        'fecha_vencimiento_pago': '2026-12-08T20:00:00Z',
    },
}


def normalizar_datos_iniciales(user_model) -> None:
    from django.utils.dateparse import parse_datetime
    from app.models import ClientePredio, Mantencion, Maquinaria, Servicio

    if not user_model.objects.filter(username='encargado_fundo').exists():
        user_model.objects.filter(username='sgam_demo_historial').update(
            username='encargado_fundo'
        )

    for apellido_demo, datos in CLIENTES_NATURALES.items():
        ClientePredio.objects.filter(
            nombre='Cliente',
            apellido=apellido_demo,
        ).update(**datos)

    for nombre_demo, (nombre_real, patente) in MAQUINARIA_NATURAL.items():
        campos = {'nombre_equipo': nombre_real}
        if patente:
            campos['patente'] = patente
        Maquinaria.objects.filter(nombre_equipo=nombre_demo).update(**campos)

    for desc_demo, desc_real in MANTENCIONES_NATURALES.items():
        Mantencion.objects.filter(descripcion=desc_demo).update(descripcion=desc_real)

    for servicio_id, campos_raw in SERVICIOS_FECHAS_NATURALES.items():
        campos = {}
        for clave, valor in campos_raw.items():
            if clave.startswith('fecha_') and isinstance(valor, str):
                campos[clave] = parse_datetime(valor)
            else:
                campos[clave] = valor
        Servicio.objects.filter(
            pk=servicio_id,
            id_usuario__username='encargado_fundo',
            fecha_inicio__year=2026,
            fecha_inicio__month=11,
        ).update(**campos)


# (año, mes, día, hora_utc, duracion_h, tipo_servicio_id, maq_id, cliente_id, cantidad, tarifa, unidad, pagado)
HISTORIAL_EJEMPLO = [
    # Octubre 2025 (5)
    (2025, 10, 4, 12, 4, 1, 1, 1, '5.00', 32000, 'hectarea', True),
    (2025, 10, 9, 13, 5, 2, 2, 2, '6.50', 39000, 'hectarea', True),
    (2025, 10, 14, 12, 4, 4, 4, 3, '4.00', 25000, 'hora', True),
    (2025, 10, 20, 11, 5, 1, 1, 4, '7.00', 32000, 'hectarea', True),
    (2025, 10, 27, 12, 4, 2, 2, 5, '4.50', 39000, 'hectarea', True),
    # Noviembre 2025 (5)
    (2025, 11, 3, 12, 5, 2, 2, 6, '5.50', 39000, 'hectarea', True),
    (2025, 11, 8, 11, 4, 1, 1, 2, '4.00', 32000, 'hectarea', True),
    (2025, 11, 13, 12, 5, 3, 3, 1, '4.50', 70000, 'hectarea', True),
    (2025, 11, 19, 13, 3, 4, 4, 4, '3.50', 25000, 'hora', True),
    (2025, 11, 26, 12, 4, 3, 3, 3, '5.00', 70000, 'hectarea', True),
    # Diciembre 2025 (5)
    (2025, 12, 2, 11, 5, 3, 3, 5, '6.00', 70000, 'hectarea', True),
    (2025, 12, 7, 12, 4, 1, 1, 6, '5.00', 33000, 'hectarea', True),
    (2025, 12, 12, 13, 4, 4, 4, 1, '4.00', 26000, 'hora', True),
    (2025, 12, 18, 12, 5, 3, 3, 2, '5.50', 70000, 'hectarea', True),
    (2025, 12, 23, 11, 4, 2, 2, 3, '4.00', 40000, 'hectarea', True),
    # Septiembre 2026 (5)
    (2026, 9, 4, 12, 4, 1, 1, 1, '5.50', 35000, 'hectarea', True),
    (2026, 9, 10, 12, 5, 2, 2, 3, '6.00', 42000, 'hectarea', True),
    (2026, 9, 15, 13, 4, 4, 4, 5, '4.00', 28000, 'hora', True),
    (2026, 9, 21, 11, 5, 1, 1, 4, '6.50', 35000, 'hectarea', True),
    (2026, 9, 28, 12, 4, 2, 2, 6, '5.00', 42000, 'hectarea', True),
    # Octubre 2026 (5)
    (2026, 10, 3, 12, 4, 1, 1, 2, '5.00', 35000, 'hectarea', True),
    (2026, 10, 8, 13, 5, 2, 2, 4, '7.00', 42000, 'hectarea', True),
    (2026, 10, 14, 11, 4, 4, 4, 6, '3.50', 28000, 'hora', True),
    (2026, 10, 20, 12, 5, 3, 3, 1, '4.00', 75000, 'hectarea', True),
    (2026, 10, 27, 12, 4, 1, 1, 5, '4.50', 35000, 'hectarea', True),
    # Noviembre 2026 (5)
    (2026, 11, 4, 12, 5, 3, 3, 3, '5.00', 75000, 'hectarea', True),
    (2026, 11, 10, 11, 4, 2, 2, 1, '6.00', 42000, 'hectarea', True),
    (2026, 11, 15, 13, 4, 4, 4, 2, '4.50', 28000, 'hora', True),
    (2026, 11, 21, 12, 5, 3, 3, 5, '4.00', 75000, 'hectarea', True),
    (2026, 11, 27, 12, 4, 1, 1, 4, '5.50', 35000, 'hectarea', False),
]


def cargar_historial_ejemplo(user_model) -> None:
    from datetime import datetime, timedelta, timezone
    from decimal import Decimal
    from app.models import (
        ClientePredio,
        EstadoPago,
        EstadoServicio,
        Maquinaria,
        Servicio,
        TipoServicio,
    )

    usuario = user_model.objects.filter(username='encargado_fundo').first()
    if not usuario:
        return

    if Servicio.objects.filter(id_usuario=usuario, fecha_inicio__year=2025).exists():
        return

    estado_finalizado = EstadoServicio.objects.filter(nombre_estado__iexact='Finalizado').first()
    estado_pagado = EstadoPago.objects.filter(nombre_estado__iexact='Pagado').first()
    estado_pendiente = EstadoPago.objects.filter(nombre_estado__iexact='Pendiente').first()
    if not (estado_finalizado and estado_pagado and estado_pendiente):
        return

    clientes_ids = set(ClientePredio.objects.values_list('pk', flat=True))
    maquinas_ids = set(Maquinaria.objects.values_list('pk', flat=True))
    tipos_ids = set(TipoServicio.objects.values_list('pk', flat=True))

    nuevos = []
    for anio, mes, dia, hora, duracion, tipo_id, maq_id, cli_id, cant, tarifa, unidad, pagado in HISTORIAL_EJEMPLO:
        if cli_id not in clientes_ids or maq_id not in maquinas_ids:
            continue
        inicio = datetime(anio, mes, dia, hora, 0, tzinfo=timezone.utc)
        termino = inicio + timedelta(hours=duracion)
        vencimiento = inicio + timedelta(days=15)
        fecha_pago = inicio + timedelta(days=3) if pagado else None
        nuevos.append(
            Servicio(
                tipo_servicio_id=tipo_id if tipo_id in tipos_ids else None,
                fecha_inicio=inicio,
                fecha_termino=termino,
                h_trabajadas=Decimal(cant),
                tarifa_aplicada=tarifa,
                unidad_cobro=unidad,
                id_estadoServicio=estado_finalizado,
                id_estadopago=estado_pagado if pagado else estado_pendiente,
                id_usuario=usuario,
                id_clientepredio_id=cli_id,
                id_maquinaria_id=maq_id,
                fecha_pago=fecha_pago,
                fecha_vencimiento_pago=vencimiento,
            )
        )

    if nuevos:
        Servicio.objects.bulk_create(nuevos)


def main() -> None:
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'SGAM.settings')
    django.setup()

    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    call_command('migrate', interactive=False)

    user_model = get_user_model()
    if not user_model.objects.filter(username__in=HISTORICAL_USERS).exists():
        call_command('loaddata', 'test/datos_demo.json')

    normalizar_datos_iniciales(user_model)
    cargar_historial_ejemplo(user_model)

    demo_user = os.getenv('DEMO_USERNAME', '').strip()
    demo_pass = os.getenv('DEMO_PASSWORD', '')
    if demo_user and demo_pass:
        user, _ = user_model.objects.get_or_create(
            username=demo_user,
            defaults={
                'is_active': True,
                'is_staff': False,
                'is_superuser': False,
            },
        )
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.set_password(demo_pass)
        user.save()

    port = os.getenv('PORT', '8080')
    cmd = [
        sys.executable,
        '-m',
        'gunicorn',
        'SGAM.wsgi:application',
        '--bind',
        f'0.0.0.0:{port}',
        '--workers',
        '2',
        '--threads',
        '4',
        '--timeout',
        '120',
    ]
    os.execvp(cmd[0], cmd)


if __name__ == '__main__':
    main()
