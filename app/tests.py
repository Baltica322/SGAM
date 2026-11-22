from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    ClientePredio, EstadoMaquina, Maquinaria, Servicio, TipoMaquinaria,
    TipoServicio,
)


class CatalogoTipoServicioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username='operador')
        cls.cliente = ClientePredio.objects.create(nombre='Ana', apellido='Rojas')
        cls.maquina = Maquinaria.objects.create(
            nombre_equipo='Tractor',
            tarifa_hectarea=12000,
            id_tipomaquina=TipoMaquinaria.objects.create(nombre_tipo='Tractor'),
            id_estadomaquina=EstadoMaquina.objects.create(nombre_estado='Operativa'),
        )
        cls.tipo = TipoServicio.objects.create(nombre='Preparación de terreno')
        cls.tipo.tipos_maquinaria.add(cls.maquina.id_tipomaquina)
        cls.inactivo = TipoServicio.objects.create(nombre='Siembra', activo=False)

    def setUp(self):
        self.client.force_login(self.usuario)
        inicio = timezone.localtime() + timedelta(days=2)
        self.datos = {
            'id_clientepredio': self.cliente.pk,
            'id_maquinaria': self.maquina.pk,
            'tipo_servicio': self.tipo.pk,
            'fecha_inicio': inicio.strftime('%Y-%m-%dT%H:%M'),
            'fecha_termino': (inicio + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'h_trabajadas': '2.50',
            'unidad_cobro': 'hectarea',
        }

    def registrar(self, **cambios):
        return self.client.post(
            reverse('registrar_arriendo'), {**self.datos, **cambios}
        )

    def test_registro_y_busqueda_con_tarifa_por_hectarea(self):
        self.assertRedirects(self.registrar(tarifa_aplicada=1), reverse('arriendos'))
        arriendo = Servicio.objects.get()
        self.assertEqual(arriendo.tipo_servicio, self.tipo)
        self.assertEqual(arriendo.tarifa_aplicada, 12000)
        self.assertEqual(arriendo.total_arriendo, Decimal('30000.00'))
        listado = self.client.get(reverse('arriendos'), {'buscar': self.tipo.nombre})
        self.assertContains(listado, self.tipo.nombre)

    def test_rechaza_tipo_ausente_inactivo_o_inexistente_y_superficie_invalida(self):
        for tipo in ('', self.inactivo.pk, 10000):
            with self.subTest(tipo=tipo):
                form = self.registrar(tipo_servicio=tipo).context['form']
                self.assertIn('tipo_servicio', form.errors)
        form = self.registrar(h_trabajadas='0').context['form']
        self.assertIn('h_trabajadas', form.errors)
        self.assertFalse(Servicio.objects.exists())

    def test_edicion_conserva_tipo_inactivo_y_tarifa_guardada(self):
        self.registrar()
        arriendo = Servicio.objects.get()
        TipoServicio.objects.filter(pk=self.tipo.pk).update(activo=False)
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hectarea=25000)
        url = reverse('editar_arriendo', args=[arriendo.pk])
        self.assertContains(self.client.get(url), 'data-tarifa-aplicada="12000"')
        self.assertRedirects(
            self.client.post(url, {**self.datos, 'h_trabajadas': '3'}),
            reverse('calendario_arriendos'),
        )
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.tipo_servicio, self.tipo)
        self.assertEqual(arriendo.total_arriendo, Decimal('36000'))
        with self.assertRaises(ProtectedError):
            self.tipo.delete()

    def test_arriendo_legacy_admite_edicion_sin_tipo(self):
        self.registrar()
        arriendo = Servicio.objects.get()
        Servicio.objects.filter(pk=arriendo.pk).update(tipo_servicio=None)
        self.assertContains(self.client.get(reverse('arriendos')), 'Sin clasificar')
        self.assertRedirects(
            self.client.post(
                reverse('editar_arriendo', args=[arriendo.pk]),
                {**self.datos, 'tipo_servicio': ''},
            ),
            reverse('calendario_arriendos'),
        )
        arriendo.refresh_from_db()
        self.assertIsNone(arriendo.tipo_servicio)
        self.assertEqual(arriendo.total_arriendo, Decimal('30000.00'))

    def test_catalogo_nativo_permite_gestion_a_personal_autorizado(self):
        listado = reverse('catalogo_servicios')
        alta = reverse('crear_tipo_servicio')
        self.assertEqual(self.client.get(listado).status_code, 403)
        self.assertEqual(self.client.post(alta, {'nombre': 'Cosecha'}).status_code, 403)
        formulario = self.client.get(reverse('registrar_arriendo'))
        self.assertNotContains(formulario, listado)

        admin = get_user_model().objects.create_superuser(
            username='administrador', email='admin@example.com', password='prueba-local'
        )
        self.client.force_login(admin)
        formulario = self.client.get(reverse('registrar_arriendo'))
        self.assertContains(formulario, listado)
        self.assertNotContains(formulario, '/admin/')
        self.assertContains(self.client.get(alta), 'Nuevo tipo de servicio')
        self.assertRedirects(self.client.post(alta, {'nombre': 'Cosecha', 'activo': 'on', 'unidad_cobro': 'hectarea'}), listado)
        tipo = TipoServicio.objects.get(nombre='Cosecha', activo=True)
        duplicado = self.client.post(alta, {'nombre': ' Cosecha ', 'activo': 'on', 'unidad_cobro': 'hectarea'})
        self.assertIn('nombre', duplicado.context['form'].errors)

        editar = reverse('editar_tipo_servicio', args=[tipo.pk])
        self.assertRedirects(self.client.post(editar, {'nombre': 'Cosecha', 'unidad_cobro': 'hectarea'}), listado)
        tipo.refresh_from_db()
        self.assertFalse(tipo.activo)
        self.assertContains(self.client.get(listado), 'Inactivo')
        self.assertNotContains(self.client.get(reverse('registrar_arriendo')), '>Cosecha</option>')

    def test_abonos_reintento_y_pago_completo(self):
        from uuid import uuid4
        from .models import Abono

        self.registrar()
        arriendo = Servicio.objects.get()
        url = reverse('registrar_pago', args=[arriendo.pk])
        referencia = uuid4()
        datos = {'monto': '12000.50', 'referencia': referencia}
        self.assertRedirects(self.client.post(url, datos), reverse('cobranza'))
        self.assertRedirects(self.client.post(url, datos), reverse('cobranza'))
        self.assertEqual(Abono.objects.count(), 1)
        self.assertEqual(Abono.objects.get().registrado_por, self.usuario)
        arriendo.refresh_from_db()
        self.assertIsNone(arriendo.fecha_pago)

        cobranza = self.client.get(reverse('cobranza'))
        self.assertEqual(cobranza.context['total_recaudado'], Decimal('12000.50'))
        self.assertEqual(cobranza.context['total_pendiente'], Decimal('17999.50'))
        self.assertContains(cobranza, 'Parcial')
        self.assertContains(cobranza, 'max="17999.50"')

        for invalido in ('18000', '-10', '1.001', ''):
            self.client.post(url, {'monto': invalido, 'referencia': uuid4()})
        self.assertEqual(Abono.objects.count(), 1)

        restante = {'monto': '17999.50', 'referencia': uuid4()}
        self.client.post(url, restante)
        self.client.post(url, restante)
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.id_estadopago.nombre_estado, 'Pagado')
        self.assertIsNotNone(arriendo.fecha_pago)
        self.assertEqual(Abono.objects.count(), 2)
        self.assertEqual(self.client.get(reverse('cobranza')).context['total_pendiente'], 0)

    def test_un_abono_bloquea_cambios_de_monto_y_eliminacion(self):
        from uuid import uuid4

        self.registrar()
        arriendo = Servicio.objects.get()
        self.client.post(reverse('registrar_pago', args=[arriendo.pk]), {
            'monto': '2000', 'referencia': uuid4(),
        })
        respuesta = self.client.post(
            reverse('editar_arriendo', args=[arriendo.pk]),
            {**self.datos, 'h_trabajadas': '3'},
        )
        self.assertContains(respuesta, 'quedan fijas')
        self.client.post(reverse('eliminar_arriendo', args=[arriendo.pk]))
        respuesta = self.client.post(
            reverse('cambiar_estado_arriendo', args=[arriendo.pk]), {'accion': 'cancelar'},
        )
        self.assertEqual(respuesta.status_code, 400)
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.total_arriendo, Decimal('30000'))

    def test_reportes_filtrados_csv_y_pagos_historicos(self):
        from .models import EstadoPago

        self.registrar()
        arriendo = Servicio.objects.get()
        arriendo.id_estadopago = EstadoPago.objects.create(nombre_estado='Pagado')
        arriendo.save(update_fields=['id_estadopago'])
        url = reverse('reportes_pagos')
        fecha = self.datos['fecha_inicio'][:10]
        filtros = {'buscar': 'Tractor', 'desde': fecha, 'hasta': fecha, 'estado': 'Pagado'}
        self.assertEqual(self.client.get(url, filtros).context['total_recaudado'], Decimal('30000'))
        self.assertEqual(self.client.get(url, {**filtros, 'estado': 'Pendiente'}).context['total_facturado'], 0)
        for formato in ('detalle', 'maquinaria', 'mensual'):
            with self.subTest(formato=formato):
                csv = self.client.get(url, {**filtros, 'exportar': formato})
                self.assertEqual(csv.headers['Content-Type'], 'text/csv; charset=utf-8')
                self.assertContains(csv, '30000')
        datos_invalidos = self.client.get(url, {'desde': '2026-02-01', 'hasta': '2026-01-01'})
        self.assertIn('hasta', datos_invalidos.context['filtros'].errors)

    def test_paginacion_conserva_busqueda_y_filtros(self):
        ClientePredio.objects.bulk_create([
            ClientePredio(nombre=f'Ana {n:02}', apellido='Rojas') for n in range(15)
        ])
        url = reverse('clientes')
        respuesta = self.client.get(url, {'buscar': 'Ana'})
        self.assertContains(respuesta, 'buscar=Ana&amp;pagina=2')
        segunda = self.client.get(url, {'buscar': 'Ana', 'pagina': 2})
        self.assertEqual(len(segunda.context['clientes']), 1)
        self.registrar()
        listado = reverse('arriendos')
        self.assertEqual(self.client.get(listado, {'tipo_servicio': self.tipo.pk}).context['total_filtrados'], 1)
        self.assertEqual(self.client.get(listado, {'tipo_servicio': 'sin-clasificar'}).context['total_filtrados'], 0)

        respuesta = self.client.get(reverse('maquinarias'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['disponibles'], 1)
        self.assertContains(respuesta, 'Disponibles')

    def test_registra_maquinaria_usando_catalogos_existentes(self):
        url = reverse('registrar_maquina')
        self.assertContains(self.client.get(reverse('maquinarias')), f'href="{url}"')
        self.assertContains(self.client.get(url), 'Registrar maquinaria')
        datos = {
            'nombre_equipo': 'Equipo nuevo', 'patente': 'ab-123',
            'id_tipomaquina': self.maquina.id_tipomaquina_id,
            'id_estadomaquina': self.maquina.id_estadomaquina_id,
            'tarifa_hectarea': '25000', 'maquina_activa': 'on',
        }
        invalida = self.client.post(url, {**datos, 'tarifa_hectarea': '0'})
        self.assertIn('tarifa_hectarea', invalida.context['form'].errors)
        self.assertRedirects(self.client.post(url, datos), reverse('maquinarias'))
        equipo = Maquinaria.objects.get(nombre_equipo='Equipo nuevo')
        self.assertEqual(equipo.tarifa_hectarea, 25000)
        self.assertEqual(equipo.patente, 'AB-123')
        editar = reverse('editar_maquina', args=[equipo.pk])
        self.assertRedirects(self.client.post(editar, {**datos, 'tarifa_hectarea': 26000}), reverse('maquinarias'))
        equipo.refresh_from_db()
        self.assertEqual(equipo.tarifa_hectarea, 26000)

    def test_registra_tipo_aparte_y_lo_reutiliza_en_equipos(self):
        Maquinaria.objects.all().delete()
        TipoMaquinaria.objects.all().delete()
        EstadoMaquina.objects.all().delete()
        alta_tipo = reverse('registrar_tipo_maquinaria') + '?origen=registro'
        alta_equipo = reverse('registrar_maquina')
        self.assertNotContains(self.client.get(alta_equipo), 'name="nuevo_tipo"')
        respuesta = self.client.post(alta_tipo, {'nombre_tipo': ' Tractor '})
        tipo = TipoMaquinaria.objects.get(nombre_tipo='Tractor')
        self.assertRedirects(respuesta, f'{alta_equipo}?tipo={tipo.pk}')
        self.assertContains(self.client.get(respuesta.url), f'value="{tipo.pk}" selected')
        self.assertContains(self.client.get(reverse('tipos_maquinaria')), 'Tractor')

        duplicado = self.client.post(alta_tipo, {'nombre_tipo': 'tractor'})
        self.assertIn('nombre_tipo', duplicado.context['form'].errors)
        self.assertEqual(TipoMaquinaria.objects.count(), 1)

        datos = {
            'nombre_equipo': 'Equipo inicial', 'id_tipomaquina': tipo.pk,
            'tarifa_hectarea': '20000', 'maquina_activa': 'on',
        }
        invalida = self.client.post(alta_equipo, {**datos, 'id_tipomaquina': ''})
        self.assertIn('id_tipomaquina', invalida.context['form'].errors)
        self.assertRedirects(self.client.post(alta_equipo, datos), reverse('maquinarias'))
        equipo = Maquinaria.objects.get()
        self.assertEqual(equipo.id_estadomaquina.nombre_estado, 'Operativa')
        self.assertTrue(equipo.maquina_activa)
        segundo = {**datos, 'nombre_equipo': 'Segundo equipo', 'id_estadomaquina': equipo.id_estadomaquina_id}
        self.assertRedirects(self.client.post(alta_equipo, segundo), reverse('maquinarias'))
        self.assertEqual(Maquinaria.objects.filter(id_tipomaquina=tipo).count(), 2)
        self.assertEqual(TipoMaquinaria.objects.count(), 1)

    def test_filtra_maquinaria_y_rechaza_combinacion_incompatible(self):
        tipo_equipo = TipoMaquinaria.objects.create(nombre_tipo='Fardera')
        enfardado = TipoServicio.objects.create(nombre='Enfardado')
        enfardado.tipos_maquinaria.add(tipo_equipo)
        fardera = Maquinaria.objects.create(
            nombre_equipo='Fardera operativa', tarifa_hectarea=20000,
            id_tipomaquina=tipo_equipo, id_estadomaquina=self.maquina.id_estadomaquina,
        )
        Maquinaria.objects.create(
            nombre_equipo='Fardera inactiva', tarifa_hectarea=10000, maquina_activa=False,
            id_tipomaquina=tipo_equipo, id_estadomaquina=self.maquina.id_estadomaquina,
        )
        formulario = self.client.get(reverse('registrar_arriendo'))
        self.assertContains(formulario, 'id="maquinaria-por-servicio"')
        self.assertEqual(formulario.context['form'].opciones_maquinaria[str(enfardado.pk)], [
            {'id': fardera.pk, 'nombre': fardera.nombre_equipo},
        ])
        invalido = self.registrar(tipo_servicio=enfardado.pk)
        self.assertIn('id_maquinaria', invalido.context['form'].errors)
        self.assertFalse(Servicio.objects.exists())
        self.assertRedirects(
            self.registrar(tipo_servicio=enfardado.pk, id_maquinaria=fardera.pk),
            reverse('arriendos'),
        )
        self.assertEqual(Servicio.objects.get().tarifa_aplicada, 20000)

    def test_conserva_asignacion_vigente_si_cambia_el_catalogo(self):
        self.registrar()
        arriendo = Servicio.objects.get()
        self.tipo.tipos_maquinaria.clear()
        url = reverse('editar_arriendo', args=[arriendo.pk])
        formulario = self.client.get(url).context['form']
        self.assertEqual(formulario.opciones_maquinaria[str(self.tipo.pk)], [
            {'id': self.maquina.pk, 'nombre': self.maquina.nombre_equipo},
        ])
        self.assertRedirects(self.client.post(url, self.datos), reverse('calendario_arriendos'))
        nuevo_tipo = TipoServicio.objects.create(nombre='Cosecha')
        invalido = self.client.post(url, {**self.datos, 'tipo_servicio': nuevo_tipo.pk})
        self.assertIn('id_maquinaria', invalido.context['form'].errors)

    def test_admin_configura_compatibilidad_desde_catalogo_sgam(self):
        admin = get_user_model().objects.create_superuser(username='gestor')
        self.client.force_login(admin)
        url = reverse('editar_tipo_servicio', args=[self.tipo.pk])
        otro = TipoMaquinaria.objects.create(nombre_tipo='Sembradora')
        self.assertContains(self.client.get(url), 'Tipos de maquinaria compatibles')
        self.assertRedirects(self.client.post(url, {
            'nombre': self.tipo.nombre, 'activo': 'on', 'unidad_cobro': 'hectarea',
            'tipos_maquinaria': [self.maquina.id_tipomaquina_id, otro.pk],
        }), reverse('catalogo_servicios'))
        self.assertEqual(set(self.tipo.tipos_maquinaria.all()), {self.maquina.id_tipomaquina, otro})

    def test_ficha_foto_e_historial_de_maquinaria(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from PIL import Image

        self.registrar()
        foto = BytesIO()
        Image.new('RGB', (12, 12), 'green').save(foto, 'PNG')
        edit_url = reverse('editar_maquina', args=[self.maquina.pk])
        detalle = reverse('detalle_maquina', args=[self.maquina.pk])
        foto_url = reverse('foto_maquina', args=[self.maquina.pk])
        datos = {
            'nombre_equipo': self.maquina.nombre_equipo,
            'id_tipomaquina': self.maquina.id_tipomaquina_id,
            'id_estadomaquina': self.maquina.id_estadomaquina_id,
            'tarifa_hectarea': 12000, 'maquina_activa': 'on',
        }
        with TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta):
            invalida = self.client.post(edit_url, {
                **datos, 'foto': SimpleUploadedFile('foto.png', b'no es una imagen'),
            })
            self.assertIn('foto', invalida.context['form'].errors)
            valida = self.client.post(edit_url, {
                **datos, 'foto': SimpleUploadedFile('equipo.png', foto.getvalue(), content_type='image/png'),
            })
            self.assertRedirects(valida, reverse('maquinarias'))
            ficha = self.client.get(detalle)
            self.assertContains(ficha, 'Historial de arriendos')
            self.assertContains(ficha, self.cliente.nombre)
            self.assertContains(ficha, foto_url)
            imagen = self.client.get(foto_url)
            self.assertEqual(imagen.headers['Content-Type'], 'image/png')
            self.assertEqual(b''.join(imagen.streaming_content), foto.getvalue())
            self.client.logout()
            self.assertRedirects(self.client.get(foto_url), '/?next=' + foto_url)

    def test_reporte_financiero_filtrado_descarga_pdf(self):
        self.registrar()
        respuesta = self.client.get(reverse('reportes_pagos'), {'exportar': 'pdf', 'buscar': 'Tractor'})
        self.assertEqual(respuesta.headers['Content-Type'], 'application/pdf')
        self.assertIn('attachment', respuesta.headers['Content-Disposition'])
        self.assertTrue(b''.join(respuesta.streaming_content).startswith(b'%PDF-'))

    def test_panel_compara_semana_mes_y_uso_de_equipos(self):
        from datetime import datetime
        from unittest.mock import patch

        from .models import EstadoServicio

        self.registrar()
        servicio = Servicio.objects.get()
        finalizado = EstadoServicio.objects.create(nombre_estado='Finalizado')
        cancelado = EstadoServicio.objects.create(nombre_estado='Cancelado')
        otro = Maquinaria.objects.create(
            nombre_equipo='Equipo sin uso', tarifa_hectarea=12000,
            id_tipomaquina=self.maquina.id_tipomaquina, id_estadomaquina=self.maquina.id_estadomaquina,
        )
        ahora = timezone.make_aware(datetime(2026, 11, 19, 12))
        servicio.fecha_inicio = ahora - timedelta(days=30)
        servicio.fecha_termino = servicio.fecha_inicio + timedelta(hours=1)
        servicio.id_estadoServicio = finalizado
        servicio.save()
        servicios = [
            (ahora - timedelta(days=1), finalizado),
            (ahora - timedelta(days=2), cancelado),
            (ahora + timedelta(days=30), finalizado),
        ]
        for inicio, estado in servicios:
            Servicio.objects.create(
                fecha_inicio=inicio, fecha_termino=inicio + timedelta(hours=1),
                tarifa_aplicada=12000, h_trabajadas=2, id_estadoServicio=estado,
                id_estadopago=servicio.id_estadopago, id_usuario=self.usuario,
                id_clientepredio=self.cliente, id_maquinaria=self.maquina, tipo_servicio=self.tipo,
            )
        with patch('app.views.timezone.now', return_value=ahora):
            panel = self.client.get(reverse('inicio'))
        self.assertEqual(panel.context['arriendos_mes_anterior'], 1)
        self.assertEqual(panel.context['arriendos_mes'], 1)
        self.assertEqual(panel.context['arriendos_semana'], 1)
        self.assertEqual(panel.context['maquina_top'], f'{self.maquina.nombre_equipo} (2)')
        self.assertEqual(panel.context['maquina_menos_usada'], f'{otro.nombre_equipo} (0)')

    def test_historial_mantenciones_valida_costo_y_fecha_y_protege_equipo(self):
        from .models import Mantencion

        hoy = timezone.localdate()
        url = reverse('mantenciones_maquina', args=[self.maquina.pk])
        datos = {
            'fecha': hoy.isoformat(), 'descripcion': 'Cambio de aceite',
            'costo': '45000.50', 'proxima_fecha': (hoy + timedelta(days=60)).isoformat(),
        }
        for campo, valor in (
            ('costo', '-1'), ('fecha', (hoy + timedelta(days=1)).isoformat()),
            ('proxima_fecha', (hoy - timedelta(days=1)).isoformat()),
        ):
            with self.subTest(campo=campo):
                respuesta = self.client.post(url, {**datos, campo: valor})
                self.assertIn(campo, respuesta.context['form'].errors)
        self.assertFalse(Mantencion.objects.exists())
        self.assertRedirects(self.client.post(url, datos), url)
        registro = Mantencion.objects.get()
        self.assertEqual(registro.registrada_por, self.usuario)
        self.assertEqual(registro.maquinaria, self.maquina)
        self.assertEqual(self.client.get(url).context['total_mantenciones'], Decimal('45000.50'))
        detalle = self.client.get(reverse('detalle_maquina', args=[self.maquina.pk]))
        self.assertContains(detalle, 'Próxima mantención')
        self.assertRedirects(
            self.client.post(reverse('eliminar_maquina', args=[self.maquina.pk])),
            reverse('maquinarias'),
        )
        self.assertTrue(Maquinaria.objects.filter(pk=self.maquina.pk).exists())
        self.assertTrue(Mantencion.objects.filter(pk=registro.pk).exists())

    def test_plan_cp01_calculo_15_hectareas_a_45000(self):
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hectarea=45000)
        self.assertRedirects(self.registrar(h_trabajadas='15'), reverse('arriendos'))
        self.assertEqual(Servicio.objects.get().total_arriendo, Decimal('675000'))

    def test_plan_cp02_cp05_rechaza_superposicion_sin_insertar(self):
        self.assertRedirects(self.registrar(), reverse('arriendos'))
        cruce = self.registrar()
        self.assertEqual(cruce.status_code, 409)
        self.assertTrue(cruce.context['form'].errors)
        self.assertContains(cruce, 'coincide con las fechas seleccionadas', status_code=409)
        self.assertEqual(Servicio.objects.count(), 1)

    def test_plan_cp03_cp04_solo_deuda_vencida_genera_alerta(self):
        from datetime import datetime
        from unittest.mock import patch

        from .models import EstadoPago, EstadoServicio

        self.registrar()
        servicio = Servicio.objects.get()
        inicio = timezone.make_aware(datetime(2026, 9, 1, 9))
        hoy = inicio + timedelta(days=34)
        servicio.fecha_inicio = inicio
        servicio.fecha_termino = inicio + timedelta(hours=2)
        servicio.fecha_vencimiento_pago = inicio + timedelta(days=30)
        servicio.id_estadoServicio = EstadoServicio.objects.create(nombre_estado='Finalizado')
        servicio.save()
        with patch('app.views.timezone.now', return_value=hoy):
            self.assertEqual(self.client.get(reverse('inicio')).context['total_vencidos_count'], 1)
            servicio.id_estadopago = EstadoPago.objects.create(nombre_estado='Pagado')
            servicio.save(update_fields=['id_estadopago'])
            self.assertEqual(self.client.get(reverse('inicio')).context['total_vencidos_count'], 0)
        self.client.logout()
        self.assertRedirects(self.client.get(reverse('inicio')), '/?next=/inicio/')

    def test_cobro_historico_por_hora_al_finalizar_y_con_tarifa_guardada(self):
        from datetime import datetime
        from unittest.mock import patch
        from uuid import uuid4

        from .models import EstadoServicio, UnidadCobro

        tipo = TipoServicio.objects.create(nombre='Uso por tiempo', unidad_cobro=UnidadCobro.HORA)
        tipo.tipos_maquinaria.add(self.maquina.id_tipomaquina)
        sin_tarifa = self.registrar(tipo_servicio=tipo.pk, unidad_cobro='hora')
        self.assertIn('unidad_cobro', sin_tarifa.context['form'].errors)

        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18000)
        EstadoServicio.objects.create(nombre_estado='Finalizado')
        inicio = timezone.make_aware(datetime(2026, 11, 19, 10))
        previo = inicio - timedelta(days=1)
        with patch('app.views.timezone.now', return_value=previo):
            registro = self.registrar(
                tipo_servicio=tipo.pk, h_trabajadas='1.50', unidad_cobro='hora',
                fecha_inicio=inicio.strftime('%Y-%m-%dT%H:%M'),
                fecha_termino='',
            )
        self.assertEqual(registro.status_code, 302)
        arriendo = Servicio.objects.get()
        # Simular un registro anterior al flujo de cantidad explícita.
        Servicio.objects.filter(pk=arriendo.pk).update(h_trabajadas=None)
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.unidad_cobro, UnidadCobro.HORA)
        self.assertEqual(arriendo.tarifa_aplicada, 18000)
        self.assertIsNone(arriendo.h_trabajadas)
        self.assertIsNone(arriendo.cantidad_cobrable)
        self.assertEqual(arriendo.total_arriendo, 0)
        self.assertContains(self.client.get(reverse('cobranza')), 'Disponible al finalizar')
        url_pago = reverse('registrar_pago', args=[arriendo.pk])
        self.client.post(url_pago, {'monto': '1000', 'referencia': uuid4()})
        self.assertFalse(arriendo.abonos.exists())

        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=25000)
        termino = inicio + timedelta(hours=1, minutes=30)
        with patch('app.views.timezone.now', return_value=termino):
            finalizado = self.client.post(
                reverse('cambiar_estado_arriendo', args=[arriendo.pk]), {'accion': 'finalizar'},
            )
        self.assertEqual(finalizado.status_code, 200)
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.fecha_termino, termino)
        self.assertEqual(arriendo.cantidad_cobrable, Decimal('1.5'))
        self.assertEqual(arriendo.total_arriendo, Decimal('27000'))
        self.client.post(url_pago, {'monto': '27000', 'referencia': uuid4()})
        self.assertEqual(arriendo.abonos.get().monto, Decimal('27000'))

    def test_cambio_de_catalogo_no_reinterpreta_arriendo_historico(self):
        from .models import UnidadCobro

        self.registrar()
        arriendo = Servicio.objects.get()
        TipoServicio.objects.filter(pk=self.tipo.pk).update(unidad_cobro=UnidadCobro.HORA)
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=20000)
        editar = reverse('editar_arriendo', args=[arriendo.pk])
        self.assertRedirects(
            self.client.post(editar, self.datos), reverse('calendario_arriendos'),
        )
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.unidad_cobro, UnidadCobro.HECTAREA)
        self.assertEqual(arriendo.total_arriendo, Decimal('30000'))

    def test_termino_programado_no_habilita_cobro_anticipado(self):
        from .models import UnidadCobro

        TipoServicio.objects.filter(pk=self.tipo.pk).update(unidad_cobro=UnidadCobro.HORA)
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=20000)
        self.assertRedirects(self.registrar(unidad_cobro='hora'), reverse('arriendos'))
        arriendo = Servicio.objects.get()
        Servicio.objects.filter(pk=arriendo.pk).update(h_trabajadas=None)
        arriendo.refresh_from_db()
        self.assertIsNotNone(arriendo.fecha_termino)
        self.assertIsNone(arriendo.cantidad_cobrable)
        self.assertEqual(arriendo.total_arriendo, 0)
        cierre = self.client.post(
            reverse('cambiar_estado_arriendo', args=[arriendo.pk]), {'accion': 'finalizar'},
        )
        self.assertEqual(cierre.status_code, 400)

    def test_ambas_tarifas_maquinaria_registro_edicion_y_consulta(self):
        datos = {
            'nombre_equipo': 'Equipo con dos tarifas', 'patente': 'xy-987',
            'id_tipomaquina': self.maquina.id_tipomaquina_id,
            'id_estadomaquina': self.maquina.id_estadomaquina_id,
            'tarifa_hectarea': '45000', 'tarifa_hora': '18000', 'maquina_activa': 'on',
        }
        alta = reverse('registrar_maquina')
        self.assertContains(self.client.get(alta), 'name="tarifa_hora"')
        self.assertRedirects(self.client.post(alta, datos), reverse('maquinarias'))
        maquina = Maquinaria.objects.get(nombre_equipo=datos['nombre_equipo'])
        self.assertEqual((maquina.tarifa_hectarea, maquina.tarifa_hora), (45000, 18000))
        editar = reverse('editar_maquina', args=[maquina.pk])
        self.assertRedirects(self.client.post(editar, {
            **datos, 'tarifa_hectarea': '46000', 'tarifa_hora': '19000',
        }), reverse('maquinarias'))
        maquina.refresh_from_db()
        self.assertEqual((maquina.tarifa_hectarea, maquina.tarifa_hora), (46000, 19000))
        consulta = self.client.get(reverse('datos_arriendo'), {'maquinaria': maquina.pk}).json()['maquinaria']
        self.assertEqual((consulta['tarifa_hectarea'], consulta['tarifa_hora']), (46000, 19000))
        self.assertContains(self.client.get(reverse('detalle_maquina', args=[maquina.pk])), 'Tarifa por hora')
        for campo in ('tarifa_hectarea', 'tarifa_hora'):
            for valor in ('0', '-1', '1.5', 'NaN', '2147483648', '999999999999999999999'):
                with self.subTest(campo=campo, valor=valor):
                    respuesta = self.client.post(editar, {**datos, campo: valor})
                    self.assertIn(campo, respuesta.context['form'].errors)
        maquina.refresh_from_db()
        self.assertEqual((maquina.tarifa_hectarea, maquina.tarifa_hora), (46000, 19000))

    def test_modalidad_explicita_independiente_del_tipo_y_total_no_manipulable(self):
        TipoServicio.objects.filter(pk=self.tipo.pk).update(unidad_cobro='hectarea')
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18001)
        self.assertRedirects(self.registrar(
            unidad_cobro='hora', h_trabajadas='1.25', tarifa_aplicada='1', total_arriendo='1',
        ), reverse('arriendos'))
        arriendo = Servicio.objects.get()
        self.assertEqual(arriendo.unidad_cobro, 'hora')
        self.assertEqual(arriendo.h_trabajadas, Decimal('1.25'))
        self.assertEqual(arriendo.tarifa_aplicada, 18001)
        self.assertEqual(arriendo.total_arriendo, Decimal('22501.25'))
        self.assertEqual(self.client.get(reverse('cobranza')).context['total_pendiente'], Decimal('22501.25'))
        eventos = self.client.get(reverse('eventos_arriendos'), {
            'start': arriendo.fecha_inicio.isoformat(),
            'end': (arriendo.fecha_inicio + timedelta(days=1)).isoformat(),
        }).json()
        evento = next(e for e in eventos if str(e['id']) == str(arriendo.pk))
        self.assertEqual(evento['extendedProps']['unidad'], 'hora')
        self.assertEqual(evento['extendedProps']['total'], 22501.25)

    def test_rechaza_cantidades_y_modalidades_invalidas(self):
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=20000)
        for unidad in ('hora', 'hectarea'):
            for cantidad in ('', '0', '-2', 'NaN', 'Infinity', '1.001', '1000000', 'abc'):
                with self.subTest(unidad=unidad, cantidad=cantidad):
                    respuesta = self.registrar(unidad_cobro=unidad, h_trabajadas=cantidad)
                    self.assertIn('h_trabajadas', respuesta.context['form'].errors)
        for unidad in ('', 'dia', 'HORAS'):
            with self.subTest(unidad=unidad):
                self.assertIn('unidad_cobro', self.registrar(unidad_cobro=unidad).context['form'].errors)
        self.assertFalse(Servicio.objects.exists())

    def test_rechaza_ambas_modalidades_sin_tarifa(self):
        for unidad, campo in (('hora', 'tarifa_hora'), ('hectarea', 'tarifa_hectarea')):
            Maquinaria.objects.filter(pk=self.maquina.pk).update(**{campo: 0})
            respuesta = self.registrar(unidad_cobro=unidad)
            self.assertIn('unidad_cobro', respuesta.context['form'].errors)
        self.assertFalse(Servicio.objects.exists())

    def test_cambio_modalidad_y_maquinaria_toma_tarifa_correcta(self):
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18000)
        self.registrar()
        arriendo = Servicio.objects.get()
        url = reverse('editar_arriendo', args=[arriendo.pk])
        datos = {**self.datos, 'unidad_cobro': 'hora', 'h_trabajadas': '3.25'}
        self.assertRedirects(self.client.post(url, datos), reverse('calendario_arriendos'))
        arriendo.refresh_from_db()
        self.assertEqual((arriendo.unidad_cobro, arriendo.tarifa_aplicada), ('hora', 18000))
        self.assertEqual(arriendo.total_arriendo, Decimal('58500.00'))
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=25000)
        self.assertRedirects(self.client.post(url, {**datos, 'h_trabajadas': '4'}), reverse('calendario_arriendos'))
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.tarifa_aplicada, 18000)
        self.assertEqual(arriendo.total_arriendo, Decimal('72000.00'))
        otra = Maquinaria.objects.create(
            nombre_equipo='Otro tractor', tarifa_hectarea=50000, tarifa_hora=21000,
            id_tipomaquina=self.maquina.id_tipomaquina, id_estadomaquina=self.maquina.id_estadomaquina,
        )
        self.assertRedirects(self.client.post(url, {**datos, 'id_maquinaria': otra.pk}), reverse('calendario_arriendos'))
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.tarifa_aplicada, 21000)
        self.assertEqual(arriendo.total_arriendo, Decimal('68250.00'))
        self.assertRedirects(self.client.post(url, {**datos, 'id_maquinaria': otra.pk, 'unidad_cobro': 'hectarea'}), reverse('calendario_arriendos'))
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.tarifa_aplicada, 50000)

    def test_abono_horario_bloquea_cambio_modalidad_y_cantidad(self):
        from uuid import uuid4
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18000)
        self.registrar(unidad_cobro='hora', h_trabajadas='2')
        arriendo = Servicio.objects.get()
        self.client.post(reverse('registrar_pago', args=[arriendo.pk]), {'monto': '1000', 'referencia': uuid4()})
        self.assertEqual(arriendo.abonos.count(), 1)
        url = reverse('editar_arriendo', args=[arriendo.pk])
        for cambios in ({'unidad_cobro': 'hectarea'}, {'h_trabajadas': '3'}):
            respuesta = self.client.post(url, {**self.datos, 'unidad_cobro': 'hora', 'h_trabajadas': '2', **cambios})
            self.assertContains(respuesta, 'quedan fijas')
        arriendo.refresh_from_db()
        self.assertEqual((arriendo.unidad_cobro, arriendo.h_trabajadas), ('hora', Decimal('2')))
        self.assertEqual(arriendo.total_arriendo, Decimal('36000'))

    def test_tipo_servicio_no_expone_ni_modifica_unidad(self):
        admin = get_user_model().objects.create_superuser(username='gestor_modalidades')
        self.client.force_login(admin)
        url = reverse('editar_tipo_servicio', args=[self.tipo.pk])
        self.assertNotContains(self.client.get(url), 'name="unidad_cobro"')
        self.assertNotContains(self.client.get(reverse('catalogo_servicios')), 'Unidad de cobro')
        self.assertRedirects(self.client.post(url, {
            'nombre': self.tipo.nombre, 'activo': 'on', 'unidad_cobro': 'hora',
            'tipos_maquinaria': [self.maquina.id_tipomaquina_id],
        }), reverse('catalogo_servicios'))
        self.tipo.refresh_from_db()
        self.assertEqual(self.tipo.unidad_cobro, 'hectarea')

    def test_finalizar_no_recalcula_horas_pactadas(self):
        from unittest.mock import patch
        from .models import EstadoServicio
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18000)
        self.registrar(unidad_cobro='hora', h_trabajadas='2.50')
        arriendo = Servicio.objects.get()
        EstadoServicio.objects.create(nombre_estado='Finalizado')
        with patch('app.views.timezone.now', return_value=arriendo.fecha_inicio + timedelta(hours=5)):
            respuesta = self.client.post(reverse('cambiar_estado_arriendo', args=[arriendo.pk]), {'accion': 'finalizar'})
        self.assertEqual(respuesta.status_code, 200)
        arriendo.refresh_from_db()
        self.assertEqual(arriendo.h_trabajadas, Decimal('2.50'))
        self.assertEqual(arriendo.total_arriendo, Decimal('45000'))

    def test_limite_decimal_coincide_con_calculo_del_navegador(self):
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=2147483647)
        self.assertRedirects(self.registrar(unidad_cobro='hora', h_trabajadas='999999.99'), reverse('arriendos'))
        arriendo = Servicio.objects.get()
        self.assertEqual(arriendo.total_arriendo, Decimal('2147483625525163.53'))

    def test_error_edicion_conserva_datos_originales_para_vista_previa(self):
        Maquinaria.objects.filter(pk=self.maquina.pk).update(tarifa_hora=18000)
        self.registrar()
        arriendo = Servicio.objects.get()
        respuesta = self.client.post(reverse('editar_arriendo', args=[arriendo.pk]), {
            **self.datos, 'unidad_cobro': 'hora', 'h_trabajadas': '0',
        })
        self.assertContains(respuesta, 'data-unidad-original="hectarea"')
        self.assertContains(respuesta, 'data-tarifa-aplicada="12000"')
        arriendo.refresh_from_db()
        self.assertEqual((arriendo.unidad_cobro, arriendo.tarifa_aplicada), ('hectarea', 12000))
