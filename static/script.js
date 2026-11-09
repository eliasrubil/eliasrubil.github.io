/*
 * JavaScript del sitio. Sin librerías. Cuatro tareas chicas e independientes:
 *   1. Armar el link de email (la dirección no está escrita en el HTML).
 *   2. Switch de idioma: recordar la elección y conservar la sección actual.
 *   3. Timeline: recalcular dónde cae "hoy" con la fecha de quien visita.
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
     Mismo cálculo que timeline_progress() en build.py, con la fecha actual:
       - un hito está "alcanzado" si su data-start ya pasó;
       - el tramo que sale de un hito alcanzado se colorea entero si el
         siguiente también se alcanzó, o hasta "hoy" si todavía no;
       - si el siguiente no tiene fecha, "hoy" va en data-open-fraction. */
  var timeline = document.querySelector('.timeline');
  if (timeline) {
    var items = Array.prototype.slice.call(timeline.children);
    var now = Date.now();
    var openFraction = parseFloat(timeline.dataset.openFraction);
    if (isNaN(openFraction)) { openFraction = 0.5; }

    var starts = items.map(function (item) {
      return item.dataset.start ? Date.parse(item.dataset.start) : null;
    });
    var reached = starts.map(function (start) {
      return start !== null && start <= now;
    });

    items.forEach(function (item, i) {
      var fill = 0;
      var hasToday = false;
      if (reached[i] && i + 1 < items.length) {
        if (reached[i + 1]) {
          fill = 1;
        } else {
          hasToday = true;
          fill = starts[i + 1] === null
            ? openFraction
            : (now - starts[i]) / Math.max(starts[i + 1] - starts[i], 1);
        }
      }
      item.classList.toggle('is-reached', reached[i]);
      item.classList.toggle('has-today', hasToday);
      item.style.setProperty('--fill', Math.min(Math.max(fill, 0), 1).toFixed(4));
    });
  }

  /* 4. Año del © --------------------------------------------------------- */
  document.querySelectorAll('[data-current-year]').forEach(function (el) {
    el.textContent = new Date().getFullYear();
  });
})();
