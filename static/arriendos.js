
document.addEventListener('DOMContentLoaded', function () {

    const formulario = document.getElementById('arriendo-form');

    if (!formulario) return;

    const urlDatos = formulario.dataset.url;

    const clienteSelect = document.getElementById('id_clientepredio');
    const tipoServicio = document.getElementById('id_tipo_servicio');
    const opcionesPorServicio = JSON.parse(document.getElementById('maquinaria-por-servicio').textContent);
    const modalidadSelect = document.getElementById('id_unidad_cobro');
    const porHora = () => modalidadSelect.value === 'hora';
    const maquinariaSelect = document.getElementById('id_maquinaria');
    const hectareasInput = document.getElementById('id_h_trabajadas');

    const clienteInfo = document.getElementById('cliente-info');
    const maquinariaInfo = document.getElementById('maquinaria-info');

    const tarifaDisplay = document.getElementById('tarifa-display');
    const hectareasDisplay = document.getElementById('hectareas-display');
    const totalDisplay = document.getElementById('total-display');

    let tarifaActual = 0;
    let ultimaSolicitud = 0;
    let maquinariaActual = null;
    const registrarButton = formulario.querySelector('button[type="submit"]');

    // Formato de moneda chilena
    const formatoPesos = valor =>
        new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            minimumFractionDigits: 0,
            maximumFractionDigits: 2
        }).format(valor);

    function formatoCentavos(centavos) {
        const decimales = centavos % 100n;
        const pesos = formatoPesos(centavos / 100n);
        return decimales ? `${pesos},${String(decimales).padStart(2, '0')}` : pesos;
    }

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

        const cantidad = Number(hectareasInput.value);
        const cantidadValida = /^\d+(?:\.\d{1,2})?$/.test(hectareasInput.value)
            && cantidad > 0 && cantidad <= 999999.99;
        const partes = hectareasInput.value.split('.');
        const centesimas = cantidadValida
            ? BigInt(partes[0]) * 100n + BigInt((partes[1] || '').padEnd(2, '0')) : 0n;
        const total = centesimas * BigInt(tarifaActual);

        const horario = porHora();
        document.querySelector('#campo-hectareas label').textContent = horario ? 'Cantidad de horas' : 'Cantidad de hectáreas';
        hectareasInput.required = true;
        hectareasInput.max = '999999.99';
        document.getElementById('etiqueta-tarifa').textContent = horario ? 'Tarifa por hora' : 'Tarifa por hectárea';
        document.getElementById('etiqueta-cantidad').textContent = horario ? 'Horas trabajadas' : 'Hectáreas';
        tarifaDisplay.textContent = formatoPesos(tarifaActual);

        hectareasDisplay.textContent =
            cantidadValida ? cantidad.toLocaleString('es-CL') : '0';

        totalDisplay.textContent = formatoCentavos(total);
        registrarButton.disabled = !cantidadValida || tarifaActual <= 0 || !modalidadSelect.value;
    }

    function tarifaPara(unidad) {
        if (!maquinariaActual) return 0;
        const conservar = maquinariaSelect.value === maquinariaInfo.dataset.maquinariaOriginal
            && unidad === maquinariaInfo.dataset.unidadOriginal;
        const tarifa = Number(conservar ? maquinariaInfo.dataset.tarifaAplicada
            : maquinariaActual[unidad === 'hora' ? 'tarifa_hora' : 'tarifa_hectarea']);
        return Number.isInteger(tarifa) && tarifa > 0 && tarifa <= 2147483647 ? tarifa : 0;
    }

    function actualizarModalidad() {
        modalidadSelect.disabled = !maquinariaActual;
        for (const opcion of modalidadSelect.options) {
            if (opcion.value) {
                opcion.disabled = tarifaPara(opcion.value) <= 0;
                opcion.textContent = (opcion.value === 'hora' ? 'Hora' : 'Hectárea')
                    + (opcion.disabled ? ' (sin tarifa disponible)' : '');
            }
        }
        tarifaActual = modalidadSelect.value ? tarifaPara(modalidadSelect.value) : 0;
        modalidadSelect.setCustomValidity(
            modalidadSelect.value && tarifaActual <= 0 ? 'Selecciona una modalidad con tarifa disponible.' : ''
        );
        actualizarTotal();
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
        maquinariaActual = null;
        actualizarModalidad();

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

                maquinariaActual = m;

                crearDetalle(maquinariaInfo, [
                    ['Nombre del equipo', m.nombre],
                    ['Patente', m.patente],
                    ['Tipo de maquinaria', m.tipo],
                    ['Estado operativo', m.estado],
                    ['Tarifa por hectárea', m.tarifa_hectarea > 0 ? formatoPesos(m.tarifa_hectarea) : 'No disponible'],
                    ['Tarifa por hora', m.tarifa_hora > 0 ? formatoPesos(m.tarifa_hora) : 'No disponible'],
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

            actualizarModalidad();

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
                ? 'No hay maquinaria compatible y operativa'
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
    modalidadSelect.addEventListener('change', actualizarModalidad);

    hectareasInput.addEventListener('input', actualizarTotal);

    // Cargar información automáticamente al abrir el formulario.
    actualizarDatos();

});
