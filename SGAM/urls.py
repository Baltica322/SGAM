from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from app import views

urlpatterns = [
    path('admin/', admin.site.urls),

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
    # Inventario de maquinaria
    path(
        'maquinarias/',
        views.maquinarias,
        name='maquinarias'
    ),

# Editar maquinaria
    path(
        'maquinarias/<int:maquina_id>/editar/',
        views.editar_maquina,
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