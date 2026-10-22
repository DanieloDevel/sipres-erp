(() => {
    "use strict";

    // Límites medidos sobre los rectángulos azules originales de 1500 × 800.
    // Cada arreglo contiene: zona, x, y, ancho y alto en porcentajes.
    const zonasPorMapa = {
        OSFRA_BODEGA_1: [
            ["RACK-A", 19.4667, 16.8750, 9.8000, 18.6250],
            ["RACK-B", 42.2667, 16.8750, 9.8000, 18.6250],
            ["RACK-C", 52.8000, 16.8750, 9.8667, 18.6250],
            ["AREA-MATERIAL", 19.4667, 36.6250, 9.8000, 59.3750],
            ["CAJAS-BOBINAS", 71.0667, 35.3750, 9.8000, 60.7500],
            ["RACK-E", 31.6000, 77.5000, 9.8667, 18.5000],
            ["RACK-D", 42.2667, 77.5000, 9.8000, 18.5000],
        ],
        OSFRA_PISO_1: [
            ["RACK-G", 43.5333, 17.3750, 7.4667, 14.1250],
            ["EPP", 59.5333, 17.3750, 7.5333, 14.1250],
            ["ZONA-CABLES", 68.0667, 17.3750, 28.4667, 14.1250],
            ["LAVABO", 2.5333, 33.2500, 6.7333, 18.6250],
            ["ESCRITORIO", 35.4667, 33.2500, 7.0000, 23.1250],
            ["HERRAMIENTA", 51.5333, 33.2500, 7.4667, 7.2500],
            ["AREA-LIBRE-DERECHA", 86.8000, 33.2500, 10.4000, 16.7500],
            ["AREA-LIBRE-IZQUIERDA", 9.6667, 52.7500, 20.4000, 27.5000],
            ["RACK-A", 35.4667, 77.6250, 9.8000, 18.6250],
            ["RACK-B", 45.8667, 77.6250, 9.8000, 18.6250],
            ["RACK-C", 56.2000, 77.6250, 9.8667, 18.6250],
            ["RACK-D", 66.6000, 77.6250, 9.8667, 18.6250],
            ["RACK-E", 77.0000, 77.6250, 9.8000, 18.6250],
            ["RACK-F", 87.4000, 77.6250, 9.8000, 18.6250],
        ],
        OSFRA_BODEGA_2: [
            ["RACK-N", 2.6667, 16.5000, 14.2667, 18.6250],
            ["RACK-M", 17.7333, 16.5000, 14.2667, 18.6250],
            ["RACK-L", 32.7333, 16.5000, 14.2667, 18.6250],
            ["RACK-K", 47.8000, 16.5000, 14.2667, 18.6250],
            ["RACK-J", 62.8667, 16.5000, 14.2667, 18.6250],
            ["RACK-I", 77.9333, 16.5000, 14.2667, 18.6250],
            ["RACK-H", 92.2000, 37.7500, 5.0000, 18.1250],
            ["RACK-O", 42.2000, 42.0000, 12.9333, 14.0000],
            ["RACK-P", 55.6000, 42.0000, 12.9333, 14.0000],
            ["RACK-Q", 68.9333, 42.0000, 12.8667, 14.0000],
            ["RACK-T", 42.2000, 56.7500, 12.9333, 13.8750],
            ["RACK-S", 55.6000, 56.7500, 12.8667, 13.8750],
            ["RACK-R", 68.9333, 56.7500, 12.8667, 13.8750],
            ["RACK-A", 2.6667, 57.6250, 10.2667, 18.6250],
            ["RACK-B", 12.9333, 77.6250, 13.4000, 18.6250],
            ["RACK-C", 27.1333, 77.6250, 13.4000, 18.6250],
            ["RACK-D", 41.2667, 77.6250, 13.4000, 18.6250],
            ["RACK-E", 55.4667, 77.6250, 13.4000, 18.6250],
            ["RACK-F", 69.6000, 77.6250, 13.4000, 18.6250],
            ["RACK-G", 83.8000, 77.6250, 13.4000, 18.6250],
        ],
        OSFRA_TRASERO: [
            ["PERCHERO-ESCALERAS", 74.5333, 16.1250, 22.8667, 11.1250],
            ["RACK-A", 91.4667, 37.3750, 5.8667, 47.1250],
            ["PERCHERO-ANDAMIOS", 68.1333, 85.2500, 22.8667, 11.2500],
        ],
    };

    Object.entries(zonasPorMapa).forEach(([mapa, zonas]) => {
        const lienzo = document.querySelector(`[data-mapa-lienzo="${mapa}"]`);
        if (!lienzo || lienzo.dataset.zonasCargadas === "1") return;
        zonas.forEach(([zona, x, y, ancho, alto]) => {
            const boton = document.createElement("button");
            boton.type = "button";
            boton.className = "mapa-zona mapa-zona-osfra";
            boton.dataset.zona = zona;
            boton.setAttribute("aria-label", `Seleccionar ${zona.replaceAll("-", " ")}`);
            boton.title = zona.replaceAll("-", " ");
            boton.style.setProperty("--x", `${x}%`);
            boton.style.setProperty("--y", `${y}%`);
            boton.style.setProperty("--w", `${ancho}%`);
            boton.style.setProperty("--h", `${alto}%`);
            lienzo.appendChild(boton);
        });
        lienzo.dataset.zonasCargadas = "1";
    });

    window.SiPREsMapasOSFRA = Object.freeze({
        totalZonas: Object.values(zonasPorMapa).reduce((total, zonas) => total + zonas.length, 0),
        mapas: Object.freeze(Object.keys(zonasPorMapa)),
    });
})();
