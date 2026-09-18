(function () {
    function actualizarReloj() {
        const horaEl = document.getElementById('miEspacioHora');
        const fechaEl = document.getElementById('miEspacioFecha');

        if (!horaEl || !fechaEl) {
            return;
        }

        const ahora = new Date();

        horaEl.textContent = ahora.toLocaleTimeString('es-MX', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit'
        });

        fechaEl.textContent = ahora.toLocaleDateString('es-MX', {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        });
    }

    function iniciarCalendario() {
        const calendarEl = document.getElementById('miEspacioCalendar');

        if (!calendarEl) {
            return;
        }

        if (!window.FullCalendar) {
            console.error('FullCalendar no cargó correctamente.');
            return;
        }

        const calendar = new FullCalendar.Calendar(calendarEl, {
            locale: 'es',
            initialView: 'dayGridMonth',
            firstDay: 1,

            height: 'auto',
            contentHeight: 'auto',
            fixedWeekCount: false,
            showNonCurrentDates: false,

            nowIndicator: true,
            navLinks: true,
            dayMaxEvents: 2,
            eventDisplay: 'block',
            eventOrder: function (a, b) {
                const prioridad = { vacaciones: 0, cumpleanos: 1 };
                const prioridadA = prioridad[a.extendedProps.tipo] ?? 5;
                const prioridadB = prioridad[b.extendedProps.tipo] ?? 5;
                return prioridadA - prioridadB;
            },

            headerToolbar: {
                left: 'prev,next today',
                center: 'title',
                right: 'dayGridMonth,listWeek'
            },

            buttonText: {
                today: 'Hoy',
                month: 'Mes',
                list: 'Agenda'
            },

            events: calendarEl.dataset.eventsUrl || []
        });

        calendar.render();

        setTimeout(function () {
            calendar.updateSize();
        }, 300);
    }

    document.addEventListener('DOMContentLoaded', function () {
        actualizarReloj();
        setInterval(actualizarReloj, 1000);

        iniciarCalendario();
    });
})();
