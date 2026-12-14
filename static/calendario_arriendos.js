document.addEventListener('DOMContentLoaded', function () {

    const elemento = document.getElementById('calendario');

    if (!elemento || typeof FullCalendar === 'undefined') return;

    const modal = document.getElementById('calendar-modal');
    const modalContent = document.getElementById('calendar-modal-content');
    const modalEdit = document.getElementById('calendar-modal-edit');

    const formEstado = document.getElementById('calendar-state-form');
    const mensajeEstado = document.getElementById('calendar-state-message');

    const btnIniciar = document.getElementById('calendar-btn-iniciar');
    const btnFinalizar = document.getElementById('calendar-btn-finalizar');
    const btnCancelar = document.getElementById('calendar-btn-cancelar');

    const urlEventos = elemento.dataset.eventsUrl;
    const urlEditar = elemento.dataset.editUrl;
    const urlEstado = elemento.dataset.stateUrl;

    let arriendoSeleccionado = null;

    const formatoPesos = valor =>
        new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            maximumFractionDigits: 0
        }).format(Number(valor) || 0);


    // CERRAR MODAL

    function cerrarModal() {
        modal.hidden = true;
    }


    // MOSTRAR INFORMACIÓN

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


    // CONFIGURAR BOTONES SEGÚN ESTADO

    function configurarAcciones(estado, pago, puedeFinalizarHorario) {

        const estadoActual = String(estado || '')
            .trim()
            .toLowerCase();

        const estadoPago = String(pago || '')
            .trim()
            .toLowerCase();

        // El inicio ahora es automático.
        btnIniciar.hidden = true;

        // Solo cancelar arriendos programados y pendientes de pago.
        btnCancelar.hidden = !(
            estadoActual === 'programado' &&
            estadoPago === 'pendiente'
        );

        // Solo finalizar servicios en curso.
        btnFinalizar.hidden = estadoActual !== 'en curso' && !puedeFinalizarHorario;

        modalEdit.hidden = ![
            'programado',
            'en curso'
        ].includes(estadoActual);

        mensajeEstado.hidden = true;
    }


    // CONFIGURACIÓN DEL CALENDARIO

    const calendario = new FullCalendar.Calendar(elemento, {

        locale: 'es',
        initialView: 'dayGridMonth',
        firstDay: 1,
        height: 'auto',
        nowIndicator: true,
        allDaySlot: false,
        slotEventOverlap: false,
        slotDuration: '01:00:00',
        slotMinTime: '07:00:00',
        slotMaxTime: '21:00:00',
        displayEventTime: false,
        eventMinHeight: 36,
        eventContent: function (info) {
            if (!info.view.type.startsWith('timeGrid') || info.event.allDay) return true;

            const { maquinaria, cliente } = info.event.extendedProps;
            const titulo = document.createElement('div');
            titulo.className = 'calendar-time-event-title';

            for (const texto of [maquinaria || info.event.title, cliente]) {
                if (!texto) continue;

                const linea = document.createElement('span');
                linea.textContent = texto;
                titulo.appendChild(linea);
            }

            return { domNodes: [titulo] };
        },
        dayMaxEvents: 3,
        eventDisplay: 'block',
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


        // COLOR SEGÚN ESTADO

        eventDidMount: function (info) {

            const estado = info.event.extendedProps.estado;
            info.el.title = info.event.title;
            info.el.setAttribute('aria-label', info.event.title);

            if (estado) {
                info.el.dataset.estado = estado.trim().toLowerCase();
            }
        },


        // ABRIR DETALLES

        eventClick: function (info) {

            const evento = info.event;
            const datos = evento.extendedProps;

            arriendoSeleccionado = evento.id;

            modalContent.replaceChildren();

            agregarDetalle(modalContent, 'Cliente', datos.cliente);
            agregarDetalle(modalContent, 'Dirección del predio', datos.predio);
            agregarDetalle(modalContent, 'Maquinaria', datos.maquinaria);
            agregarDetalle(modalContent, 'Patente', datos.patente);
            agregarDetalle(modalContent, 'Estado', datos.estado);
            agregarDetalle(modalContent, 'Estado del pago', datos.pago);
            const porHora = datos.unidad === 'hora';
            agregarDetalle(modalContent, porHora ? 'Horas trabajadas' : 'Hectáreas',
                datos.cantidad ?? 'Por calcular');

            agregarDetalle(
                modalContent,
                porHora ? 'Tarifa por hora' : 'Tarifa por hectárea',
                formatoPesos(datos.tarifa)
            );

            agregarDetalle(
                modalContent,
                'Total del arriendo',
                datos.cobro_sin_finalizar ? 'Al finalizar' : formatoPesos(datos.total)
            );

            const opcionesFecha = {
                dateStyle: 'medium',
                timeStyle: 'short',
                timeZone: 'America/Santiago',
                hour12: false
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

            configurarAcciones(datos.estado, datos.pago, datos.puede_finalizar_horario);

            modal.hidden = false;
        }

    });

    calendario.render();
    // Actualizar los eventos cada 30 segundos.
    setInterval(function () {

        if (modal.hidden) {
            calendario.refetchEvents();
        }

    }, 30000);


    // CAMBIAR ESTADO DEL ARRIENDO

    formEstado.addEventListener('submit', async function (event) {

        event.preventDefault();

        if (!arriendoSeleccionado || !event.submitter) return;

        const accion = event.submitter.value;

        const confirmaciones = {
            iniciar: '¿Deseas iniciar este servicio?',
            finalizar: '¿Deseas finalizar este servicio?',
            cancelar: '¿Deseas cancelar este arriendo?'
        };

        if (!window.confirm(confirmaciones[accion])) return;

        const url = urlEstado.replace(
            '/0/estado/',
            `/${encodeURIComponent(arriendoSeleccionado)}/estado/`
        );

        const datos = new FormData(formEstado);

        datos.set('accion', accion);

        const botones = [
            btnIniciar,
            btnFinalizar,
            btnCancelar
        ];

        botones.forEach(boton => {
            boton.disabled = true;
        });

        mensajeEstado.hidden = true;

        try {

            const respuesta = await fetch(url, {
                method: 'POST',
                body: datos,
                credentials: 'same-origin'
            });

            const resultado = await respuesta.json();

            if (!respuesta.ok || !resultado.success) {
                throw new Error(
                    resultado.error || 'No se pudo actualizar el estado.'
                );
            }

            cerrarModal();

            // Recargar eventos desde la base de datos.
            calendario.refetchEvents();

        } catch (error) {

            mensajeEstado.textContent = error.message;
            mensajeEstado.hidden = false;

        } finally {

            botones.forEach(boton => {
                boton.disabled = false;
            });
        }

    });


    // EVENTOS DEL MODAL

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