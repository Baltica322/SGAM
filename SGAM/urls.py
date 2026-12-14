import os
from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from app import views

urlpatterns = [
    # Login principal
    path('', auth_views.LoginView.as_view(
        template_name='login.html'
    ), name='login'),

    # Página de inicio después de iniciar sesión
    path('inicio/', views.inicio, name='inicio'),

    # Gestión de arriendos
    path(
        'arriendos/',
        views.arriendos,
        name='arriendos'
    ),
    # Creación de arriendos
    path(
        'arriendos/registrar/',
        views.registrar_arriendo,
        name='registrar_arriendo'
    ),
    # Edición de arriendos
    path(
        'arriendos/<int:arriendo_id>/editar/',
        views.editar_arriendo,
        name='editar_arriendo'
    ),
    # Eliminación de arriendos
    path(
        'arriendos/<int:arriendo_id>/eliminar/',
        views.eliminar_arriendo,
        name='eliminar_arriendo'
    ),

    # Listado de arriendos
    path(
        'datos-arriendo/',
        views.datos_arriendo,
        name='datos_arriendo'
    ),

    # Calendario de arriendos
    path(
    'arriendos/calendario/',
    views.calendario_arriendos,
    name='calendario_arriendos'
    ),

    # Eventos del calendario
    path(
        'arriendos/eventos/',
        views.eventos_arriendos,
        name='eventos_arriendos'
    ),
    path('tipos-de-maquinaria/', views.tipos_maquinaria, name='tipos_maquinaria'),
    path('tipos-de-maquinaria/registrar/', views.registrar_tipo_maquinaria, name='registrar_tipo_maquinaria'),
    path('tipos-de-maquinaria/<int:tipo_id>/editar/', views.editar_tipo_maquinaria, name='editar_tipo_maquinaria'),
    path('maquinarias/registrar/', views.guardar_maquina, name='registrar_maquina'),

    path('maquinarias/<int:maquina_id>/', views.detalle_maquina, name='detalle_maquina'),
    path('maquinarias/<int:maquina_id>/mantenciones/', views.mantenciones_maquina, name='mantenciones_maquina'),
    path('maquinarias/<int:maquina_id>/foto/', views.foto_maquina, name='foto_maquina'),

    # Inventario de maquinaria
    path(
        'maquinarias/',
        views.maquinarias,
        name='maquinarias'
    ),

# Editar maquinaria
    path(
        'maquinarias/<int:maquina_id>/editar/',
        views.guardar_maquina,
        name='editar_maquina'
    ),

    # Eliminar maquinaria
    path(
        'maquinarias/<int:maquina_id>/eliminar/',
        views.eliminar_maquina,
        name='eliminar_maquina'
    ),

    path(
        'maquinarias/<int:maquina_id>/estado/',
        views.cambiar_estado_maquina,
        name='cambiar_estado_maquina'
    ),

    path('clientes/',
        views.clientes,
        name='clientes'
    ),

    path(
    'clientes/registrar/',
    views.registrar_cliente,
    name='registrar_cliente'
    ),

    path(
        'clientes/<int:cliente_id>/editar/',
        views.editar_cliente,
        name='editar_cliente'
    ),

    path(
        'clientes/<int:cliente_id>/eliminar/',
        views.eliminar_cliente,
        name='eliminar_cliente'
    ),

    path(
        'analisis-financiero/',
        views.analisis_financiero,
        name='analisis_financiero'
    ),

    path('tipos-de-servicio/', views.catalogo_servicios, name='catalogo_servicios'),
    path('tipos-de-servicio/nuevo/', views.guardar_tipo_servicio, name='crear_tipo_servicio'),
    path('tipos-de-servicio/<int:tipo_id>/editar/', views.guardar_tipo_servicio, name='editar_tipo_servicio'),

    path('cobranza/', views.reportes_pagos, {'cobranza': True}, name='cobranza'),

    path(
    'reportes-pagos/',
    views.reportes_pagos,
    name='reportes_pagos'
    ),

    path(
    'reportes-pagos/<int:arriendo_id>/registrar/',
    views.registrar_pago,
    name='registrar_pago'
    ),

    # Cambiar estado del arriendo
    path(
        'arriendos/<int:arriendo_id>/estado/',
        views.cambiar_estado_arriendo,
        name='cambiar_estado_arriendo'
    ),

    # Cerrar sesión
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
]

if os.getenv('ENABLE_ADMIN', 'False').lower() == 'true':
    urlpatterns.insert(0, path('admin/', admin.site.urls))