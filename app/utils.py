from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Servicio, EstadoServicio, Maquinaria


def actualizar_estados_arriendos():

    ahora = timezone.now()

    estado_en_curso = EstadoServicio.objects.filter(
        nombre_estado__iexact='En curso'
    ).first()

    if not estado_en_curso:
        return 0

    # Buscar arriendos que ya pueden comenzar.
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

            # Bloquear maquinaria durante la comprobación.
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

            # Comprobar nuevamente que el servicio siga programado.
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

            # Evitar iniciar dos servicios para la misma máquina.
            ocupada = Servicio.objects.filter(
                id_maquinaria=maquina,
                id_estadoServicio__nombre_estado__iexact='En curso'
            ).exclude(
                pk=arriendo.pk
            ).exists()

            if ocupada:
                continue

            # Cambiar estado automáticamente.
            arriendo.id_estadoServicio = estado_en_curso

            arriendo.save(
                update_fields=['id_estadoServicio']
            )

            actualizados += 1

    return actualizados