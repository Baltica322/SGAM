
document.addEventListener('DOMContentLoaded', function () {

    const elemento = document.getElementById('calendario');

    if (!elemento || typeof FullCalendar === 'undefined') return;

    const modal = document.getElementById('calendar-modal');
    const modalContent = document.getElementById('calendar-modal-content');
    const modalEdit = document.getElementById('calendar-modal-edit');

    const urlEventos = elemento.dataset.eventsUrl;
    const urlEditar = elemento.dataset.editUrl;

    const formatoPesos = valor =>
        new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            maximumFractionDigits: 0
        }).format(Number(valor) || 0);

    function cerrarModal() {
        modal.hidden = true;
    }

    function agregarDetalle(contenedor, etiqueta, valor) {
        const fila = document.createElement('div');
        fila.className = 'calendar-detail-row';

        const titulo = document.createElement('span');
        titulo.textContent = etiqueta;

        const contenido = document.createElement('strong');
        contenido.textContent = valor ?? 'Sin registrar';

        fila.append(titulo, contenido);
        contenedor.appendChild(fila);
    }

    const calendario = new FullCalendar.Calendar(elemento, {
        locale: 'es',
        initialView: 'dayGridMonth',
        firstDay: 1,
        height: 'auto',
        nowIndicator: true,
        displayEventTime: false,
        dayMaxEvents: 3,
        eventDisplay: 'block',
        displayEventTime: false,
        fixedWeekCount: false,

        headerToolbar: {
            left: 'prev,next today',
            center: 'title',
            right: 'dayGridMonth,timeGridWeek,timeGridDay'
        },

        buttonText: {
            today: 'Hoy',
            month: 'Mes',
            week: 'Semana',
            day: 'Día'
        },

        events: urlEventos,
        eventDidMount: function(info) {
            const estado = info.event.extendedProps.estado;

            if (estado) {
                info.el.dataset.estado = estado.toLowerCase();
            }
        },

        eventClick: function (info) {
            const evento = info.event;
            const datos = evento.extendedProps;

            modalContent.replaceChildren();

            agregarDetalle(modalContent, 'Cliente', datos.cliente);
            agregarDetalle(modalContent, 'Dirección del predio', datos.predio);
            agregarDetalle(modalContent, 'Maquinaria', datos.maquinaria);
            agregarDetalle(modalContent, 'Patente', datos.patente);
            agregarDetalle(modalContent, 'Estado', datos.estado);
            agregarDetalle(modalContent, 'Estado del pago', datos.pago);
            agregarDetalle(modalContent, 'Hectáreas', datos.hectareas);
            agregarDetalle(modalContent, 'Tarifa por hectárea',
                formatoPesos(datos.tarifa));
            agregarDetalle(modalContent, 'Total estimado',
                formatoPesos(datos.total));

            const opcionesFecha = {
                dateStyle: 'medium',
                timeStyle: 'short'
            };

            agregarDetalle(
                modalContent,
                'Inicio',
                evento.start
                    ? evento.start.toLocaleString('es-CL', opcionesFecha)
                    : 'Sin registrar'
            );

            agregarDetalle(
                modalContent,
                'Término',
                datos.sinTermino
                    ? 'Sin definir'
                    : evento.end
                        ? evento.end.toLocaleString('es-CL', opcionesFecha)
                        : 'Sin registrar'
            );

            modalEdit.href = urlEditar.replace(
                '/0/editar/',
                `/${encodeURIComponent(evento.id)}/editar/`
            );

            // La vista de edición aplicará sus propias restricciones.
            modal.hidden = false;
        }
    });

    calendario.render();

    document.getElementById('calendar-modal-close')
        .addEventListener('click', cerrarModal);

    document.getElementById('calendar-modal-cancel')
        .addEventListener('click', cerrarModal);

    modal.addEventListener('click', function (event) {
        if (event.target === modal) cerrarModal();
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !modal.hidden) {
            cerrarModal();
        }
    });
});
