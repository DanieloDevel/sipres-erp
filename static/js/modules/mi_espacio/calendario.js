(function () {

    let calendar = null;
    let resizeTimer = null;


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