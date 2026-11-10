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

    # Página de arriendos
    path(
        'crear-arriendo/',
        views.crear_arriendo,
        name='crear_arriendo'
    ),

    # Página para crear máquinas
    path(
    'crear-maquina/',
    views.crear_maquina,
    name='crear_maquina'
    ),

    path(
    'datos-arriendo/',
    views.datos_arriendo,
    name='datos_arriendo'
    ),

    # Cerrar sesión
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
]