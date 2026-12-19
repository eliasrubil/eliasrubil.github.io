/*
 * JavaScript del sitio. Sin librerías. Cuatro tareas chicas e independientes:
 *   1. Armar el link de email (la dirección no está escrita en el HTML).
 *   2. Switch de idioma: recordar la elección y conservar la sección actual.
 *   3. Timeline: ubicar "hoy" con la fecha de quien visita.
 *   4. Año del © al día.
 * La página funciona sin este archivo: el timeline queda con el estado
 * calculado en el build y el email muestra un texto alternativo.
 * (Se carga con `defer`, así que el HTML ya está listo cuando corre.)
 */
(function () {
  'use strict';

  /* 1. Email -------------------------------------------------------------
     <a data-user="nombre" data-domain="ejemplo.com" hidden> pasa a ser un
     mailto: real recién en el navegador. */
  document.querySelectorAll('a[data-user][data-domain]').forEach(function (link) {
    link.href = 'mailto:' + link.dataset.user + '@' + link.dataset.domain;
    link.hidden = false;
  });

  /* 2. Idioma ------------------------------------------------------------
     Al hacer clic en ES | EN guardamos la elección (la raíz la lee para
     decidir si redirige) y agregamos el ancla de la sección que se está
     viendo, para caer en el mismo lugar de la otra página. */
  function currentSectionId() {
    var sections = document.querySelectorAll('main section[id], footer[id]');
    var current = '';
    sections.forEach(function (section, index) {
      // La última sección cuyo inicio ya pasó el tercio superior de la pantalla.
      if (index > 0 && section.getBoundingClientRect().top <= window.innerHeight / 3) {
        current = section.id;
      }
    });
    return current; // '' = todavía en la primera sección: sin ancla
  }

  document.querySelectorAll('a[data-lang-switch]').forEach(function (link) {
    link.addEventListener('click', function () {
      try {
        localStorage.setItem('lang', link.dataset.langSwitch);
      } catch (e) { /* navegación privada o almacenamiento bloqueado: seguimos igual */ }
      var id = currentSectionId();
      link.href = link.href.split('#')[0] + (id ? '#' + id : '');
    });
  });

  /* 3. Timeline ----------------------------------------------------------
     Mismo cálculo que axis_fraction() en build.py, con la fecha actual: la
     posición de "hoy" en el eje (0 = arriba, 1 = abajo). data-scale trae, por
     año, dónde empieza y cuánto ocupa ("2026:0.1111:0.3056;..."), porque los
     años pueden tener distinto alto. El CSS usa --t para la línea punteada y
     para cortar cada barra entre sólido y rayado. */
  var gantt = document.querySelector('.gantt[data-scale]');
  if (gantt) {
    var today = new Date();
    var year = today.getFullYear();
    var rows = gantt.dataset.scale.split(';').map(function (row) {
      var parts = row.split(':');
      return { year: +parts[0], y: +parts[1], h: +parts[2] };
    });
    var t = year < rows[0].year ? 0 : 1;
    rows.forEach(function (row) {
      if (row.year === year) {
        var start = Date.UTC(year, 0, 1);
        var within = (Date.UTC(year, today.getMonth(), today.getDate()) - start) / (Date.UTC(year + 1, 0, 1) - start);
        t = row.y + within * row.h;
      }
    });
    gantt.style.setProperty('--t', t.toFixed(4));
  }

  /* 4. Año del © --------------------------------------------------------- */
  document.querySelectorAll('[data-current-year]').forEach(function (el) {
    el.textContent = new Date().getFullYear();
  });
})();
