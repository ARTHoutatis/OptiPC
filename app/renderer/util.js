// Mise en forme : texte, tailles, dates, icônes.
(function (O) {
  'use strict';

  O.esc = function (v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  // OptiPC habillée façon Windows XP ?
  O.xp = function () { return document.documentElement.dataset.style === 'xp'; };

  O.icon = function (name, size, cls) {
    return (
      '<svg class="ic ' + (cls || '') + '" width="' + (size || 18) + '" height="' + (size || 18) +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      O.ICONS[name] + '</svg>'
    );
  };

  O.bytes = function (n) {
    if (!isFinite(n) || n <= 0) return '0 o';
    var units = ['o', 'Ko', 'Mo', 'Go', 'To'];
    var i = 0;
    while (n >= 1024 && i < units.length - 1) {
      n /= 1024;
      i += 1;
    }
    return new Intl.NumberFormat('fr-FR', { maximumFractionDigits: i === 0 || n >= 100 ? 0 : 1 }).format(n) + ' ' + units[i];
  };

  O.plural = function (n, one, many) {
    return n + ' ' + (n > 1 ? many || one + 's' : one);
  };

  function valid(iso) {
    var d = iso ? new Date(iso) : null;
    return d && !isNaN(d.getTime()) ? d : null;
  }

  O.date = function (iso) {
    var d = valid(iso);
    return d ? d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
  };

  O.time = function (iso) {
    var d = valid(iso);
    return d ? d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }) : '';
  };

  // « aujourd'hui à 12:43 », « hier à 18:02 », « le 20 décembre 2026 à 09:15 ».
  O.when = function (iso) {
    var n = O.daysSince(iso);
    return (n === 0 ? 'aujourd\'hui' : n === 1 ? 'hier' : 'le ' + O.date(iso)) + ' à ' + O.time(iso);
  };

  O.daysSince = function (iso) {
    var d = valid(iso);
    if (!d) return null;
    var now = new Date();
    var a = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
    var b = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    return Math.max(0, Math.round((b - a) / 86400000));
  };

  O.duration = function (from, to) {
    var s = Math.round(Math.max(0, new Date(to) - new Date(from)) / 1000);
    if (s < 60) return s < 1 ? "moins d'une seconde" : s + ' s';
    return Math.floor(s / 60) + ' min' + (s % 60 ? ' ' + (s % 60) + ' s' : '');
  };

  O.errorText = function (e) {
    return e && e.message ? e.message : String(e);
  };
})(window.Opti);
