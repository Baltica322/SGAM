document.addEventListener('DOMContentLoaded', function () {

    const datosMaquinarias = JSON.parse(
        document.getElementById('datos-grafico-maquinarias').textContent
    );

    const datosMensuales = JSON.parse(
        document.getElementById('datos-grafico-mensual').textContent
    );

    if (typeof Chart === 'undefined') {
        console.error('No se pudo cargar Chart.js');
        return;
    }

    const formatoCLP = new Intl.NumberFormat('es-CL', {
        style: 'currency',
        currency: 'CLP',
        maximumFractionDigits: 0
    });


    const opcionesComunes = {
        responsive: true,
        maintainAspectRatio: false,

        layout: {
            padding: {
                top: 8,
                right: 8,
                bottom: 0,
                left: 0
            }
        },

        plugins: {
            legend: {
                position: 'bottom',
                labels: {
                    color: '#64786c',
                    font: {
                        size: 11
                    },
                    boxWidth: 11,
                    boxHeight: 11,
                    padding: 16,
                    usePointStyle: true,
                    pointStyle: 'circle'
                }
            },

            tooltip: {
                backgroundColor: '#17382b',
                titleColor: '#ffffff',
                bodyColor: '#ffffff',
                padding: 12,
                cornerRadius: 8,
                callbacks: {
                    label: function(contexto) {
                        return contexto.dataset.label + ': ' +
                            formatoCLP.format(contexto.parsed.y);
                    }
                }
            }
        },

        scales: {
            x: {
                grid: {
                    display: false
                },
                border: {
                    display: false
                },
                ticks: {
                    color: '#7b8e83',
                    font: {
                        size: 11
                    },
                    maxRotation: 0,
                    autoSkip: true
                }
            },

            y: {
                beginAtZero: true,
                border: {
                    display: false,
                    dash: [4, 4]
                },
                grid: {
                    color: '#edf1ed'
                },
                ticks: {
                    color: '#7b8e83',
                    font: {
                        size: 10
                    },
                    maxTicksLimit: 5,
                    callback: function(valor) {
                        if (valor >= 1000000) {
                            return '$' + (valor / 1000000)
                                .toLocaleString('es-CL', {
                                    maximumFractionDigits: 1
                                }) + 'M';
                        }

                        if (valor >= 1000) {
                            return '$' + (valor / 1000)
                                .toLocaleString('es-CL', {
                                    maximumFractionDigits: 0
                                }) + ' mil';
                        }

                        return '$' + valor;
                    }
                }
            }
        }
    };

    // GRÁFICO POR MAQUINARIA
    new Chart(
        document.getElementById('graficoMaquinarias'),
        {
            type: 'bar',
            data: {
                labels: datosMaquinarias.map(
                    item => item.maquinaria
                ),
                datasets: [
                    {
                        label: 'Facturado',
                        data: datosMaquinarias.map(
                            item => item.facturado
                        ),
                        backgroundColor: '#2b6046',
                        borderRadius: 5,
                        maxBarThickness: 65,
                    },
                    {
                        label: 'Recaudado',
                        data: datosMaquinarias.map(
                            item => item.recaudado
                        ),
                        backgroundColor: '#60a5fa',
                        borderRadius: 5
                    }
                ]
            },
            options: opcionesComunes
        }
    );

    // =====================================
    // GRÁFICO MENSUAL
    // =====================================

    const unSoloMes = datosMensuales.length <= 1;

    new Chart(
        document.getElementById('graficoMensual'),
        {
            type: unSoloMes ? 'bar' : 'line',

            data: {
                labels: datosMensuales.map(
                    item => item.mes
                ),

                datasets: [
                    {
                        label: 'Facturado',

                        data: datosMensuales.map(
                            item => item.facturado
                        ),

                        backgroundColor: '#2b6046',
                        borderColor: '#2b6046',

                        borderWidth: 2,
                        borderRadius: 6,
                        maxBarThickness: 55,

                        tension: 0.3,
                        pointRadius: 4,
                        pointHoverRadius: 6
                    },
                    {
                        label: 'Recaudado',

                        data: datosMensuales.map(
                            item => item.recaudado
                        ),

                        backgroundColor: '#60a5fa',
                        borderColor: '#60a5fa',

                        borderWidth: 2,
                        borderRadius: 6,
                        maxBarThickness: 55,

                        tension: 0.3,
                        pointRadius: 4,
                        pointHoverRadius: 6
                    }
                ]
            },

            options: opcionesComunes
        }
    );


});
