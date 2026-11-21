"""Pruebas en tablas temporales de la BD existente, sin crear otra base.

Ejecutar: python probar_cobros_mariadb.py
Las tablas temporales solo viven en esta conexión. No se ejecutan migraciones,
flush ni borrados sobre las tablas persistentes. CREATE ... LIKE no copia FKs;
por eso se complementa con una prueba transaccional sobre las tablas reales.
"""
import hashlib
import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'SGAM.settings')
os.environ['USE_SQLITE'] = 'False'
sys.dont_write_bytecode = True

import django
django.setup()

from django.apps import apps
from django.db import connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import setup_test_environment, teardown_test_environment


def huella(tablas):
    resultado = {}
    with connection.cursor() as cursor:
        for tabla in tablas:
            cursor.execute('SELECT * FROM ' + connection.ops.quote_name(tabla))
            filas = sorted(hashlib.sha256(repr(fila).encode()).digest() for fila in cursor.fetchall())
            resultado[tabla] = (len(filas), hashlib.sha256(b''.join(filas)).hexdigest())
    return resultado


def prueba_persistente():
    """Comprueba FKs y escritura/lectura reales; revierte todos los datos propios."""
    from datetime import timedelta
    from decimal import Decimal
    from uuid import uuid4
    from django.contrib.auth import get_user_model
    from django.test import Client
    from django.urls import reverse
    from django.utils import timezone
    from app.models import ClientePredio, EstadoMaquina, Maquinaria, Servicio, TipoMaquinaria, TipoServicio

    with transaction.atomic(), patch('app.views.actualizar_estados_arriendos'):
        marca = uuid4().hex[:12]
        usuario = get_user_model().objects.create_user(username='verificacion_' + marca)
        cliente = ClientePredio.objects.create(nombre='Prueba ' + marca, apellido='Temporal')
        tipo_equipo = TipoMaquinaria.objects.create(nombre_tipo='Prueba ' + marca)
        estado = EstadoMaquina.objects.create(nombre_estado='Operativa')
        tipo = TipoServicio.objects.create(nombre='Prueba ' + marca)
        tipo.tipos_maquinaria.add(tipo_equipo)
        client = Client()
        client.force_login(usuario)
        datos = dict(nombre_equipo='Prueba ' + marca, id_tipomaquina=tipo_equipo.pk,
                     id_estadomaquina=estado.pk, tarifa_hectarea=45000, tarifa_hora=18000,
                     maquina_activa='on')
        assert client.post(reverse('registrar_maquina'), datos).status_code == 302
        maquina = Maquinaria.objects.get(nombre_equipo=datos['nombre_equipo'])
        assert (maquina.tarifa_hectarea, maquina.tarifa_hora) == (45000, 18000)
        assert client.post(reverse('editar_maquina', args=[maquina.pk]), {
            **datos, 'tarifa_hora': 20000, 'tarifa_hectarea': 46000,
        }).status_code == 302
        maquina.refresh_from_db()
        assert (maquina.tarifa_hectarea, maquina.tarifa_hora) == (46000, 20000)
        for n, unidad in enumerate(('hectarea', 'hora')):
            inicio = timezone.localtime() + timedelta(days=300 + n)
            datos_arriendo = dict(
                id_clientepredio=cliente.pk, tipo_servicio=tipo.pk, id_maquinaria=maquina.pk,
                fecha_inicio=inicio.strftime('%Y-%m-%dT%H:%M'),
                fecha_termino=(inicio + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M'),
                unidad_cobro=unidad, h_trabajadas='2.50', tarifa_aplicada=1,
            )
            respuesta = client.post(reverse('registrar_arriendo'), datos_arriendo)
            assert respuesta.status_code == 302, respuesta.context['form'].errors
            arriendo = Servicio.objects.get(id_clientepredio=cliente, unidad_cobro=unidad)
            tarifa = 46000 if unidad == 'hectarea' else 20000
            assert arriendo.tarifa_aplicada == tarifa
            assert arriendo.h_trabajadas == Decimal('2.50')
            assert arriendo.total_arriendo == Decimal('2.50') * tarifa
            respuesta = client.post(reverse('editar_arriendo', args=[arriendo.pk]), {
                **datos_arriendo, 'h_trabajadas': '3.25',
            })
            assert respuesta.status_code == 302, respuesta.context['form'].errors
            arriendo.refresh_from_db()
            assert arriendo.total_arriendo == Decimal('3.25') * tarifa
        for nombre in ('clientes', 'maquinarias', 'arriendos', 'calendario_arriendos',
                       'eventos_arriendos', 'cobranza', 'inicio', 'reportes_pagos'):
            parametros = {'start': inicio.isoformat(), 'end': (inicio + timedelta(days=1)).isoformat()} if nombre == 'eventos_arriendos' else {}
            assert client.get(reverse(nombre), parametros).status_code == 200, nombre
        assert client.get(reverse('mantenciones_maquina', args=[maquina.pk])).status_code == 200
        transaction.set_rollback(True)
    print('OK: registro, edición, consulta y cálculo en tablas reales; transacción revertida.')


def main():
    if not __debug__:
        raise RuntimeError('Ejecuta las pruebas sin -O para mantener las comprobaciones de seguridad.')
    assert connection.vendor == 'mysql'
    assert connection.settings_dict['NAME'] == 'bdd_fundosancarlos'
    with connection.cursor() as cursor:
        cursor.execute('SELECT VERSION()')
        print('Servidor:', cursor.fetchone()[0], '| Base:', connection.settings_dict['NAME'])
        cursor.execute('SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()')
        motores = dict(cursor.fetchall())
    tablas = sorted({m._meta.db_table for m in apps.get_models(include_auto_created=True)})
    assert all(motores.get(t) == 'InnoDB' for t in tablas), 'Se requieren tablas InnoDB existentes.'
    antes = huella(tablas)
    setup_test_environment()
    resultado = None
    try:
        with override_settings(ALLOWED_HOSTS=['testserver']):
            prueba_persistente()
        assert huella(tablas) == antes, 'Los registros persistentes cambiaron.'
        with connection.cursor() as cursor:
            for tabla in tablas:
                nombre = connection.ops.quote_name(tabla)
                temporal = connection.ops.quote_name('sgam_test_' + tabla)
                cursor.execute(f'CREATE TEMPORARY TABLE {temporal} LIKE {nombre}')
                cursor.execute(f'SELECT COUNT(*) FROM {temporal}')
                assert cursor.fetchone()[0] == 0
        conexion_temporal = connection.connection
        suite = unittest.defaultTestLoader.loadTestsFromName('app.tests')

        def validar_suite(grupo):
            for test in grupo:
                if isinstance(test, unittest.TestSuite):
                    validar_suite(test)
                else:
                    assert isinstance(test, TestCase), 'Solo TestCase transaccionales.'
        validar_suite(suite)

        def proteger_conexion(execute, sql, params, many, context):
            assert connection.connection is conexion_temporal, 'Conexión temporal perdida.'
            assert not sql.lstrip().upper().startswith(('DROP ', 'TRUNCATE ', 'ALTER ', 'CREATE ', 'FLUSH ')), sql[:50]
            for tabla in tablas:
                sql = sql.replace(connection.ops.quote_name(tabla), connection.ops.quote_name('sgam_test_' + tabla))
            if sql.lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE ')):
                import re
                destino = re.match(r'\s*(?:INSERT(?: IGNORE)? INTO|UPDATE|DELETE FROM)\s+`([^`]+)`', sql, re.I)
                assert destino and destino[1] in {'sgam_test_' + t for t in tablas}, 'Escritura fuera de tablas temporales.'
            return execute(sql, params, many, context)

        with connection.execute_wrapper(proteger_conexion), override_settings(ALLOWED_HOSTS=['testserver']):
            resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        # Cerrar elimina solamente las tablas TEMPORARY de esta sesión.
        connection.close()
        despues = huella(tablas)
        teardown_test_environment()
        assert antes == despues, 'La huella de los registros persistentes cambió.'
        print('OK: huellas de filas idénticas en', len(tablas), 'tablas persistentes.')
        connection.close()
    return 0 if resultado and resultado.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
