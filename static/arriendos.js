
document.addEventListener('DOMContentLoaded', function () {

    const formulario = document.getElementById('arriendo-form');

    if (!formulario) return;

    const urlDatos = formulario.dataset.url;

    const clienteSelect = document.getElementById('id_clientepredio');
    const tipoServicio = document.getElementById('id_tipo_servicio');
    const opcionesPorServicio = JSON.parse(document.getElementById('maquinaria-por-servicio').textContent);
    const unidadesPorServicio = JSON.parse(document.getElementById('unidades-por-servicio').textContent);
    const porHora = () => unidadesPorServicio[tipoServicio.value] === 'hora';
    const maquinariaSelect = document.getElementById('id_maquinaria');
    const hectareasInput = document.getElementById('id_h_trabajadas');

    const clienteInfo = document.getElementById('cliente-info');
    const maquinariaInfo = document.getElementById('maquinaria-info');

    const tarifaDisplay = document.getElementById('tarifa-display');
    const hectareasDisplay = document.getElementById('hectareas-display');
    const totalDisplay = document.getElementById('total-display');

    let tarifaActual = 0;
    let ultimaSolicitud = 0;

    // Formato de moneda chilena
    const formatoPesos = valor =>
        new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            maximumFractionDigits: 0
        }).format(valor);

    // Crear fichas informativas de forma segura
    function crearDetalle(contenedor, campos) {

        contenedor.replaceChildren();

        const grid = document.createElement('div');
        grid.className = 'detail-grid';

        campos.forEach(([etiqueta, valor]) => {

            const elemento = document.createElement('div');

            const titulo = document.createElement('span');
            titulo.textContent = etiqueta;

            const contenido = document.createElement('strong');
            contenido.textContent =
                valor !== null && valor !== undefined && valor !== ''
                    ? valor
                    : 'No registrado';

            elemento.append(titulo, contenido);
            grid.appendChild(elemento);
        });

        contenedor.appendChild(grid);
    }

    // Mostrar mensaje cuando no hay selección
    function mostrarMensaje(contenedor, mensaje) {

        const parrafo = document.createElement('p');
        parrafo.className = 'empty-info';
        parrafo.textContent = mensaje;

        contenedor.replaceChildren(parrafo);
    }

    // Calcular el total del arriendo
    function actualizarTotal() {

        const hectareas = Number(hectareasInput.value) || 0;

        const total = tarifaActual * hectareas;

        const horario = porHora();
        document.getElementById('campo-hectareas').hidden = horario;
        hectareasInput.disabled = horario;
        document.getElementById('etiqueta-tarifa').textContent = horario ? 'Tarifa por hora' : 'Tarifa por hectárea';
        document.getElementById('etiqueta-cantidad').textContent = horario ? 'Horas trabajadas' : 'Hectáreas';
        tarifaDisplay.textContent = formatoPesos(tarifaActual);

        hectareasDisplay.textContent =
            horario ? 'Al finalizar' : hectareas.toLocaleString('es-CL');

        totalDisplay.textContent = horario ? 'Por calcular' : formatoPesos(total);
    }

    // Obtener información del cliente y maquinaria
    async function actualizarDatos() {

        // Identificar cada solicitud para evitar respuestas antiguas.
        const solicitudActual = ++ultimaSolicitud;

        const parametros = new URLSearchParams();

        if (clienteSelect.value) {
            parametros.append('cliente', clienteSelect.value);
        }

        if (maquinariaSelect.value) {
            parametros.append('maquinaria', maquinariaSelect.value);
        }

        // Reiniciar tarifa mientras se consulta la maquinaria.
        tarifaActual = 0;
        actualizarTotal();

        try {

            const respuesta = await fetch(
                `${urlDatos}?${parametros.toString()}`
            );

            if (!respuesta.ok) {
                throw new Error('No se pudieron obtener los datos.');
            }

            const datos = await respuesta.json();

            // Ignorar respuestas de solicitudes anteriores.
            if (solicitudActual !== ultimaSolicitud) return;

            // INFORMACIÓN DEL CLIENTE
            if (datos.cliente) {

                const c = datos.cliente;

                crearDetalle(clienteInfo, [
                    ['Nombre completo', `${c.nombre} ${c.apellido}`],
                    ['Teléfono', c.telefono],
                    ['Correo', c.correo],
                    ['Dirección del predio', c.direccion]
                ]);

            } else {

                mostrarMensaje(
                    clienteInfo,
                    'Selecciona un cliente para visualizar sus datos.'
                );
            }

            // INFORMACIÓN DE MAQUINARIA
            if (datos.maquinaria) {

                const m = datos.maquinaria;

                const maquinariaOriginal = maquinariaInfo.dataset.maquinariaOriginal;
                const unidad = porHora() ? 'hora' : 'hectarea';
                const conservarTarifa = maquinariaSelect.value === maquinariaOriginal
                    && maquinariaInfo.dataset.unidadOriginal === unidad;
                const tarifa = conservarTarifa
                    ? maquinariaInfo.dataset.tarifaAplicada
                    : (porHora() ? m.tarifa_hora : m.tarifa);
                tarifaActual = Number(tarifa) || 0;

                crearDetalle(maquinariaInfo, [
                    ['Nombre del equipo', m.nombre],
                    ['Patente', m.patente],
                    ['Tipo de maquinaria', m.tipo],
                    ['Estado operativo', m.estado],
                    ['Habilitación',
                        m.habilitada === false
                            ? 'Deshabilitada'
                            : 'Habilitada'
                    ]
                ]);

            } else {

                tarifaActual = 0;

                mostrarMensaje(
                    maquinariaInfo,
                    'Selecciona una maquinaria para visualizar sus características.'
                );
            }

            actualizarTotal();

        } catch (error) {

            // No mostrar errores de solicitudes que ya fueron reemplazadas.
            if (solicitudActual !== ultimaSolicitud) return;

            console.error('Error al cargar información:', error);

            mostrarMensaje(
                clienteInfo,
                'No fue posible cargar la información del cliente.'
            );

            mostrarMensaje(
                maquinariaInfo,
                'No fue posible cargar la información de la maquinaria.'
            );

            tarifaActual = 0;
            actualizarTotal();
        }
    }


    function filtrarMaquinaria() {
        const seleccion = maquinariaSelect.value;
        const opciones = opcionesPorServicio[tipoServicio.value] || [];
        let texto = 'Selecciona una maquinaria';
        if (!opciones.length) {
            texto = tipoServicio.value
                ? (porHora() ? 'No hay maquinaria compatible con tarifa por hora' : 'No hay maquinaria compatible y operativa')
                : 'Selecciona primero un tipo de servicio';
        }
        maquinariaSelect.replaceChildren(new Option(texto, ''));
        for (const equipo of opciones) {
            const id = String(equipo.id);
            maquinariaSelect.add(new Option(equipo.nombre, id, false, id === seleccion));
        }
    }

    tipoServicio.addEventListener('change', () => {
        filtrarMaquinaria();
        actualizarDatos();
    });
    filtrarMaquinaria();

    // Eventos de selección y escritura
    clienteSelect.addEventListener('change', actualizarDatos);

    maquinariaSelect.addEventListener('change', actualizarDatos);

    hectareasInput.addEventListener('input', actualizarTotal);

    // Cargar información automáticamente al abrir el formulario.
    actualizarDatos();

});
