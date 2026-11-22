document.addEventListener('DOMContentLoaded', function () {

    if (typeof Chart === 'undefined') return;

    // CONFIGURACIÓN GENERAL

    Chart.defaults.font.family =
        '"Segoe UI", Roboto, Arial, sans-serif';

    Chart.defaults.font.size = 11;

    Chart.defaults.color = '#64786c';

    const colores = {
        verde: '#2b6046',
        verdeClaro: '#b5c9bb',
        pagado: '#15803d',
        parcial: '#2563eb',
        pendiente: '#d97706',
        vencido: '#dc2626',
        sinFinalizar: '#94a3b8',
        fondo: '#e6eee8'
    };


    // FORMATO DE MONEDA

    const formatoPesos = valor =>
        new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            maximumFractionDigits: 0
        }).format(Number(valor) || 0);


    // LEER DATOS DE DJANGO

    function leerDatos(id, defecto = []) {

        const elemento = document.getElementById(id);

        if (!elemento) return defecto;

        try {
            return JSON.parse(elemento.textContent);
        } catch (error) {
            console.error('Error al leer datos:', id, error);
            return defecto;
        }
    }


    const maquinas = leerDatos('datos-grafico-maquinarias');

    const meses = leerDatos('datos-grafico-mensual');

    const estados = leerDatos('datos-grafico-estados');

    const eficiencia = Number(
        leerDatos('datos-eficiencia', 0)
    ) || 0;


    // CONFIGURACIÓN COMPARTIDA

    function opcionesBarras(horizontal = false) {

        return {
            responsive: true,
            maintainAspectRatio: false,
            indexAxis: horizontal ? 'y' : 'x',

            interaction: {
                mode: 'index',
                intersect: false,
                axis: horizontal ? 'y' : 'x'
            },

            plugins: {

                legend: {
                    position: 'top',
                    align: 'end',

                    labels: {
                        usePointStyle: true,
                        pointStyle: 'circle',
                        padding: 18
                    }
                },

                tooltip: {
                    backgroundColor: '#17382b',
                    padding: 12,
                    cornerRadius: 8,

                    callbacks: {
                        label: function (contexto) {

                            return contexto.dataset.label
                                + ': '
                                + formatoPesos(contexto.raw);
                        }
                    }
                }
            },

            scales: {

                x: {
                    beginAtZero: horizontal,

                    grid: {
                        display: horizontal,
                        color: '#edf1ed'
                    },

                    ticks: horizontal
                        ? {callback: valor => formatoPesos(valor)}
                        : {}
                },

                y: {
                    beginAtZero: !horizontal,

                    grid: {
                        display: !horizontal,
                        color: '#edf1ed'
                    },

                    ticks: horizontal
                        ? {}
                        : {callback: valor => formatoPesos(valor)}
                }
            }
        };
    }


    // ==========================================
    // GRÁFICO MENSUAL
    // ==========================================

    const canvasMensual =
        document.getElementById('graficoMensual');

    if (canvasMensual) {

        new Chart(canvasMensual, {

            type: 'bar',

            data: {
                labels: meses.map(item => item.mes),

                datasets: [
                    {
                        label: 'Facturado',

                        data: meses.map(
                            item => Number(item.facturado)
                        ),

                        backgroundColor: colores.verdeClaro,
                        borderRadius: 5,
                        maxBarThickness: 45
                    },

                    {
                        label: 'Recaudado',

                        data: meses.map(
                            item => Number(item.recaudado)
                        ),

                        backgroundColor: colores.verde,
                        borderRadius: 5,
                        maxBarThickness: 45
                    }
                ]
            },

            options: opcionesBarras()
        });
    }


    // ==========================================
    // GRÁFICO POR MAQUINARIA
    // ==========================================

    const canvasMaquinas =
        document.getElementById('graficoMaquinarias');

    if (canvasMaquinas) {

        const ranking = [...maquinas].sort(
            (a, b) => Number(b.facturado) - Number(a.facturado)
        );

        // Ajustar altura según la cantidad de equipos.
        canvasMaquinas.parentElement.style.height =
            `${Math.max(280, ranking.length * 55 + 70)}px`;

        new Chart(canvasMaquinas, {

            type: 'bar',

            data: {

                labels: ranking.map(
                    item => item.maquinaria
                ),

                datasets: [
                    {
                        label: 'Facturado',

                        data: ranking.map(
                            item => Number(item.facturado)
                        ),

                        backgroundColor: colores.verdeClaro,
                        borderRadius: 5,
                        maxBarThickness: 23
                    },

                    {
                        label: 'Recaudado',

                        data: ranking.map(
                            item => Number(item.recaudado)
                        ),

                        backgroundColor: colores.verde,
                        borderRadius: 5,
                        maxBarThickness: 23
                    }
                ]
            },

            options: opcionesBarras(true)
        });
    }


    // ==========================================
    // DISTRIBUCIÓN DE ESTADOS DE PAGO
    // ==========================================

    const canvasEstados =
        document.getElementById('graficoEstadosPago');

    const coloresEstados = {
        'Pagado': colores.pagado,
        'Parcial': colores.parcial,
        'Pendiente': colores.pendiente,
        'Vencido': colores.vencido,
        'Sin finalizar': colores.sinFinalizar
    };

    if (canvasEstados) {

        const totalEstados = estados.reduce(
            (total, item) => total + Number(item.cantidad),
            0
        );

        const sinDatos = totalEstados === 0;

        new Chart(canvasEstados, {

            type: 'doughnut',

            data: {

                labels: sinDatos
                    ? ['Sin datos']
                    : estados.map(item => item.estado),

                datasets: [{
                    data: sinDatos
                        ? [1]
                        : estados.map(item => Number(item.cantidad)),

                    backgroundColor: sinDatos
                        ? [colores.fondo]
                        : estados.map(item =>
                            coloresEstados[item.estado] || '#94a3b8'
                        ),

                    borderColor: '#ffffff',
                    borderWidth: 3,
                    hoverOffset: 5
                }]
            },

            options: {

                responsive: true,
                maintainAspectRatio: false,
                cutout: '68%',

                plugins: {

                    legend: {
                        position: 'bottom',

                        labels: {
                            usePointStyle: true,
                            pointStyle: 'circle',
                            padding: 15
                        }
                    },

                    tooltip: {

                        enabled: !sinDatos,

                        callbacks: {

                            label: function (contexto) {

                                const porcentaje = totalEstados
                                    ? contexto.raw / totalEstados * 100
                                    : 0;

                                return `${contexto.label}: ${
                                    contexto.raw
                                } (${porcentaje.toFixed(1)}%)`;
                            }
                        }
                    }
                }
            }
        });
    }


    // ==========================================
    // MEDIDOR DE EFICIENCIA
    // ==========================================

    const canvasEficiencia =
        document.getElementById('graficoEficiencia');

    if (canvasEficiencia) {

        const porcentaje = Math.min(
            100,
            Math.max(0, eficiencia)
        );

        new Chart(canvasEficiencia, {

            type: 'doughnut',

            data: {

                labels: ['Recaudado', 'Pendiente'],

                datasets: [{
                    data: [porcentaje, 100 - porcentaje],

                    backgroundColor: [
                        colores.verde,
                        colores.fondo
                    ],

                    borderWidth: 0,
                    borderRadius: 6,
                    hoverOffset: 0
                }]
            },

            options: {

                responsive: true,
                maintainAspectRatio: false,
                cutout: '82%',

                events: [],

                plugins: {
                    legend: {
                        display: false
                    },

                    tooltip: {
                        enabled: false
                    }
                }
            }
        });
    }

});