document.addEventListener("DOMContentLoaded", () => {
    function getJsonData(elementId, fallback = {}) {
        const element = document.getElementById(elementId);

        if (!element) {
            return fallback;
        }

        try {
            return JSON.parse(element.textContent);
        } catch (error) {
            console.error(`Error leyendo datos de gráfica: ${elementId}`, error);
            return fallback;
        }
    }

    const chartEstadosData = getJsonData("grafica-estados-data", {
        labels: [],
        values: [],
    });

    const chartEmpresasData = getJsonData("grafica-empresas-data", {
        labels: [],
        values: [],
    });

    const chartTendenciaData = getJsonData("grafica-tendencia-data", {
        labels: [],
        completas: [],
        incidencias: [],
    });

    const colorAzul = "#1764ff";
    const colorVerde = "#12b76a";
    const colorRojo = "#f04438";
    const colorAmarillo = "#f79009";
    const colorNaranja = "#fb6514";
    const colorGris = "#98a2b3";
    const colorMorado = "#7a5af8";

    const themeStyle = getComputedStyle(document.querySelector('.de-executive') || document.body);
    const chartText = themeStyle.getPropertyValue('--sipres-text').trim() || '#344054';
    const chartMuted = themeStyle.getPropertyValue('--sipres-muted').trim() || '#667085';
    const defaultOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: {
                labels: {
                    color: chartText,
                    font: {
                        size: 12,
                        weight: "600",
                    },
                },
            },
        },
    };

    function tieneDatos(...series) {
        return series.some((values) => (
            Array.isArray(values)
            && values.some((value) => Number(value) > 0)
        ));
    }

    function prepararContenedorGrafica(canvas, ...series) {
        if (!canvas) {
            return false;
        }

        const container = canvas.closest("[data-chart-container]");
        const emptyState = container?.querySelector("[data-chart-empty]");
        const hayDatos = tieneDatos(...series);

        canvas.hidden = !hayDatos;
        if (emptyState) {
            emptyState.hidden = hayDatos;
        }

        return hayDatos;
    }

    const estadosCanvas = document.getElementById("chartEstados");
    const estadosTienenDatos = prepararContenedorGrafica(
        estadosCanvas,
        chartEstadosData.values
    );

    if (window.Chart && estadosTienenDatos) {
        new Chart(estadosCanvas, {
            type: "doughnut",
            data: {
                labels: chartEstadosData.labels,
                datasets: [
                    {
                        data: chartEstadosData.values,
                        backgroundColor: chartEstadosData.colors,
                        borderWidth: 0,
                        hoverOffset: 8,
                    },
                ],
            },
            options: {
                ...defaultOptions,
                cutout: "70%",
                plugins: {
                    ...defaultOptions.plugins,
                    legend: { display: false },
                },
            },
            plugins: [{
                id: 'deDonutTotal',
                afterDraw(chart) {
                    const {ctx, chartArea} = chart;
                    if (!chartArea) return;
                    const x = (chartArea.left + chartArea.right) / 2;
                    const y = (chartArea.top + chartArea.bottom) / 2;
                    ctx.save();
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'middle';
                    ctx.fillStyle = chartText;
                    ctx.font = '700 23px system-ui';
                    ctx.fillText(Number(chartEstadosData.total || 0).toLocaleString('es-MX'), x, y - 9);
                    ctx.fillStyle = chartMuted;
                    ctx.font = '11px system-ui';
                    ctx.fillText('Registros', x, y + 12);
                    ctx.restore();
                },
            }],
        });
    }

    const empresasCanvas = document.getElementById("chartEmpresas");
    const empresasTienenDatos = prepararContenedorGrafica(
        empresasCanvas,
        chartEmpresasData.values
    );

    if (window.Chart && empresasTienenDatos) {
        new Chart(empresasCanvas, {
            type: "bar",
            data: {
                labels: chartEmpresasData.labels,
                datasets: [
                    {
                        label: "Incidencias",
                        data: chartEmpresasData.values,
                        backgroundColor: colorAzul,
                        borderRadius: 10,
                        maxBarThickness: 46,
                    },
                ],
            },
            options: {
                ...defaultOptions,
                scales: {
                    x: {
                        ticks: {
                            color: chartMuted,
                            font: {
                                weight: "600",
                            },
                        },
                        grid: {
                            display: false,
                        },
                    },
                    y: {
                        beginAtZero: true,
                        ticks: {
                            color: chartMuted,
                            precision: 0,
                        },
                        grid: {
                            color: "rgba(102, 112, 133, 0.14)",
                        },
                    },
                },
            },
        });
    }

    const tendenciaCanvas = document.getElementById("chartTendencia");
    const tendenciaTieneDatos = prepararContenedorGrafica(
        tendenciaCanvas,
        chartTendenciaData.completas,
        chartTendenciaData.incidencias
    );

    if (window.Chart && tendenciaTieneDatos) {
        new Chart(tendenciaCanvas, {
            type: "line",
            data: {
                labels: chartTendenciaData.labels,
                datasets: [
                    {
                        label: "Completas",
                        data: chartTendenciaData.completas,
                        borderColor: colorVerde,
                        backgroundColor: "rgba(18, 183, 106, 0.12)",
                        borderWidth: 3,
                        tension: 0.35,
                        fill: true,
                        pointRadius: 3,
                    },
                    {
                        label: "Incidencias",
                        data: chartTendenciaData.incidencias,
                        borderColor: colorRojo,
                        backgroundColor: "rgba(240, 68, 56, 0.12)",
                        borderWidth: 3,
                        tension: 0.35,
                        fill: true,
                        pointRadius: 3,
                    },
                ],
            },
            options: {
                ...defaultOptions,
                scales: {
                    x: {
                        ticks: {
                            color: chartMuted,
                            maxRotation: 40,
                            maxTicksLimit: 11,
                            minRotation: 0,
                            font: {
                                size: 10,
                                weight: "600",
                            },
                        },
                        grid: {
                            display: false,
                        },
                    },
                    y: {
                        beginAtZero: true,
                        ticks: {
                            color: chartMuted,
                            precision: 0,
                        },
                        grid: {
                            color: "rgba(102, 112, 133, 0.14)",
                        },
                    },
                },
            },
        });
    }
});
