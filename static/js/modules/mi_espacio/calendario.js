(function () {

    let calendar = null;
    let resizeTimer = null;
    let calendarResizeObserver = null;
    let lastObservedCalendarWidth = null;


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


    function obtenerMaximoEventos() {

        if (window.innerWidth <= 720) {
            return 2;
        }

        if (window.innerWidth <= 1100) {
            return 3;
        }

        return 4;

    }


    function iniciarCalendario() {

        const calendarEl = document.getElementById('miEspacioCalendar');

        if (!calendarEl) {
            return;
        }


        if (!window.FullCalendar) {

            console.error(
                'FullCalendar no cargó correctamente.'
            );

            return;
        }


        calendar = new FullCalendar.Calendar(
            calendarEl,
            {

                locale: 'es',

                initialView: 'dayGridMonth',

                firstDay: 1,

                dayHeaderFormat: {
                    weekday: 'short'
                },


                height: 'auto',

                contentHeight: 'auto',

                fixedWeekCount: false,

                showNonCurrentDates: false,

                expandRows: true,


                nowIndicator: true,

                navLinks: true,


                dayMaxEvents: obtenerMaximoEventos(),

                moreLinkClick: 'popover',

                eventDisplay: 'block',


                eventOrder: function (a, b) {

                    const prioridad = {
                        vacaciones: 0,
                        cumpleanos: 1
                    };

                    const prioridadA =
                        prioridad[a.extendedProps.tipo] ?? 5;

                    const prioridadB =
                        prioridad[b.extendedProps.tipo] ?? 5;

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


                events:
                    calendarEl.dataset.eventsUrl || [],

                dateClick: function (info) {
                    const input = document.getElementById('eventoPersonalInicio');
                    if (input) input.value = info.dateStr.slice(0, 10) + 'T09:00';
                    const modalEl = document.getElementById('modalEventoPersonal');
                    if (modalEl && window.bootstrap) window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
                },

                eventClick: function (info) {
                    if (info.event.extendedProps.tipo !== 'PERSONAL') return;
                    if (!window.confirm('¿Eliminar este evento personal?')) return;
                    const template = calendarEl.dataset.deleteUrlTemplate || '';
                    const id = info.event.extendedProps.evento_id;
                    const token = document.querySelector('#formEventoPersonal [name=csrfmiddlewaretoken]');
                    fetch(template.replace('/0/', '/' + id + '/'), {
                        method: 'POST',
                        headers: {'X-CSRFToken': token ? token.value : '', 'X-Requested-With': 'XMLHttpRequest'}
                    }).then((response) => {
                        if (!response.ok) throw new Error('No fue posible eliminar el evento.');
                        info.event.remove();
                    }).catch((error) => window.alert(error.message));
                },


                eventDidMount: function (info) {

                    if (info.event.title) {

                        info.el.setAttribute(
                            'title',
                            info.event.title
                        );

                    }

                }

            }
        );


        calendar.render();


        setTimeout(function () {

            calendar.updateSize();

        }, 250);

        if (window.ResizeObserver) {
            calendarResizeObserver = new ResizeObserver(function (entries) {
                const calendarEntry = entries.find(function (entry) {
                    return entry.target === calendarEl;
                });

                if (!calendarEntry) {
                    return;
                }

                const observedWidth = Math.round(calendarEntry.contentRect.width);
                const widthChanged = observedWidth !== lastObservedCalendarWidth;
                lastObservedCalendarWidth = observedWidth;

                if (!widthChanged || observedWidth <= 0) {
                    return;
                }

                window.clearTimeout(resizeTimer);
                resizeTimer = window.setTimeout(
                    actualizarCalendarioResponsive,
                    80
                );
            });
            calendarResizeObserver.observe(calendarEl);
        }

    }


    function actualizarCalendarioResponsive() {

        if (!calendar) {
            return;
        }


        calendar.setOption(
            'dayMaxEvents',
            obtenerMaximoEventos()
        );


        calendar.updateSize();

    }


    document.addEventListener(
        'DOMContentLoaded',
        function () {

            actualizarReloj();

            setInterval(
                actualizarReloj,
                1000
            );


            iniciarCalendario();

            const form = document.getElementById('formEventoPersonal');
            if (form) form.addEventListener('submit', function (event) {
                event.preventDefault();
                const calendarEl = document.getElementById('miEspacioCalendar');
                const errorEl = document.getElementById('eventoPersonalError');
                fetch(calendarEl.dataset.createUrl, {
                    method: 'POST', body: new FormData(form),
                    headers: {'X-Requested-With': 'XMLHttpRequest'}
                }).then(async (response) => {
                    const payload = await response.json();
                    if (!response.ok) throw new Error(payload.error || 'No fue posible guardar el evento.');
                    if (errorEl) errorEl.classList.add('d-none');
                    bootstrap.Modal.getOrCreateInstance(document.getElementById('modalEventoPersonal')).hide();
                    form.reset();
                    calendar.refetchEvents();
                }).catch((error) => {
                    if (errorEl) { errorEl.textContent = error.message; errorEl.classList.remove('d-none'); }
                });
            });

        }
    );


    window.addEventListener(
        'resize',
        function () {

            window.clearTimeout(
                resizeTimer
            );


            resizeTimer = window.setTimeout(
                actualizarCalendarioResponsive,
                180
            );

        }
    );

})();
