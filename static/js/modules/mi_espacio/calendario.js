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
            nowIndicator: true,
            navLinks: true,
            dayMaxEvents: 3,
            eventDisplay: 'block',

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
    }

    document.addEventListener('DOMContentLoaded', function () {
        actualizarReloj();
        setInterval(actualizarReloj, 1000);

        iniciarCalendario();
    });
})();