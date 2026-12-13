from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Servicio, EstadoServicio, Maquinaria



def actualizar_estados_arriendos():

    ahora = timezone.localtime(timezone.now())
    print("Hora local:", ahora)

    print("\n========== RELOJ SGAM ==========")
    print("Hora Django UTC:", timezone.now())
    print("Hora Django Chile:", timezone.localtime())
    print("Zona configurada:", timezone.get_current_timezone())
    print("================================")

    estado_en_curso = EstadoServicio.objects.filter(
        nombre_estado__iexact='En curso'
    ).first()

    if not estado_en_curso:
        return 0

    # Buscar servicios programados cuyo período incluya la hora actual.
    arriendos_pendientes = Servicio.objects.filter(
        id_estadoServicio__nombre_estado__iexact='Programado',
        fecha_inicio__lte=ahora
    ).filter(
        Q(fecha_termino__gt=ahora) |
        Q(fecha_termino__isnull=True)
    ).order_by('fecha_inicio', 'pk')

    candidatos = list(
        arriendos_pendientes.values_list(
            'pk',
            'id_maquinaria_id'
        )
    )
    

    actualizados = 0

    for arriendo_id, maquina_id in candidatos:

        with transaction.atomic():

            # Bloquear la maquinaria para evitar inicios simultáneos.
            maquina = (
                Maquinaria.objects.select_for_update()
                .filter(pk=maquina_id)
                .first()
            )

            if not maquina:
                continue

            if not maquina.maquina_activa:
                continue

            if (
                maquina.id_estadomaquina.nombre_estado
                .strip().lower() != 'operativa'
            ):
                continue

            # Volver a comprobar el estado y el período del servicio.
            arriendo = (
                Servicio.objects.select_for_update()
                .filter(
                    pk=arriendo_id,
                    id_maquinaria=maquina,
                    id_estadoServicio__nombre_estado__iexact='Programado',
                    fecha_inicio__lte=ahora
                )
                .filter(
                    Q(fecha_termino__gt=ahora) |
                    Q(fecha_termino__isnull=True)
                )
                .first()
            )

            if not arriendo:
                continue

            # Evitar dos servicios simultáneos para la misma maquinaria.
            ocupada = Servicio.objects.filter(
                id_maquinaria=maquina,
                id_estadoServicio__nombre_estado__iexact='En curso'
            ).exclude(
                pk=arriendo.pk
            ).exists()

            if ocupada:
                continue

            # Iniciar automáticamente el servicio.
            arriendo.id_estadoServicio = estado_en_curso

            arriendo.save(
                update_fields=['id_estadoServicio']
            )

            actualizados += 1

    return actualizados
