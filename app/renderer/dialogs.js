// Fenêtres : confirmation, choix de l'optimisation, progression, résultat.
(function (O) {
  'use strict';
  var esc = O.esc;

  function frame(title, body, actions, cls) {
    return '<div class="overlay"><div class="modal ' + (cls || '') + '" role="dialog" aria-modal="true" aria-labelledby="dlg-title" tabindex="-1"><h2 id="dlg-title">' + title + '</h2>' + body +
      (actions ? '<div class="modal-actions">' + actions + '</div>' : '') + '</div></div>';
  }

  function uac() {
    return '<p class="notice">' + O.icon('shield', 18) + '<span>Windows va demander votre accord. Cliquez sur <strong>Oui</strong>.</span></p>';
  }

  // Après un changement de fréquence : sans réponse, l'ancienne revient toute seule.
  function keepRate(d) {
    return frame('Garder ' + d.hz + ' Hz ?', '<p>Si l\'image est mauvaise, ne touchez à rien : l\'écran revient à ' + d.before + ' Hz dans <strong id="rate-left">' + d.left + '</strong> secondes.</p>',
      O.button('Revenir à ' + d.before + ' Hz', 'rate-back', { cls: 'btn-ghost' }) + O.button('Garder', 'rate-keep', { cls: 'btn-primary' }));
  }

  function confirm(d) {
    return frame(esc(d.title), '<p>' + esc(d.message) + '</p>' + (d.names && d.names.length ? '<p><strong>' + O.plural(d.names.length, 'appli') + ' sur ce PC :</strong></p><p class="names">' + esc(d.names.join(', ')) + '.</p>' : '') + (d.admin ? uac() : ''),
      O.button('Annuler', 'close', { cls: 'btn-ghost' }) + O.button(d.confirmLabel, 'confirm', { cls: d.danger ? 'btn-danger' : 'btn-primary' }));
  }

  // Tout ce qu'OptiPC peut faire tout seul en ce moment, sans rien de risqué.
  O.optimizeItems = function (scan) {
    var updaters = scan.startup.candidates.map(function (c) { return c.name; }).join(', ');
    return O.categories(scan).filter(function (c) { return c.recommended; }).map(function (c) {
      return { key: 'cat:' + c.id, name: c.def.name, desc: c.def.description, value: c.dirty ? O.bytes(c.bytes) : '', admin: c.def.admin };
    }).concat(
      O.tweaks(scan).filter(function (t) { return !t.def.optional && (t.state === 'off' || t.state === 'partial'); }).map(function (t) {
        return { key: 'tweak:' + t.id, name: t.def.name, desc: t.id === 'startup' && updaters ? updaters + '.' : t.def.description, admin: t.def.admin };
      }),
      scan.trim.enabled === false ? { key: 'task:trim-enable', name: 'Garder le SSD rapide', desc: 'Rallume TRIM, un réglage normal de Windows.', admin: true } : [],
      O.diskCheck(scan).tone === 'todo' ? { key: 'task:check-disk', name: 'Vérifier le disque', desc: 'Quelques minutes. Vous pouvez continuer à utiliser le PC.', admin: true } : []
    );
  };

  function optimize(d, s) {
    var all = O.optimizeItems(s.scan);
    var chosen = all.filter(function (i) { return d.keys.has(i.key); });
    if (!all.length) return frame('Tout est déjà fait', '<p>Il n\'y a rien à optimiser pour le moment.</p>', O.button('Fermer', 'close', { cls: 'btn-primary' }));
    return frame('Optimiser mon PC', '<p>Voici ce qu\'OptiPC va faire. Décochez ce que vous ne voulez pas.</p><div class="pick">' + all.map(function (i) {
      return '<label class="row row-check"><input type="checkbox" data-act="pick" data-id="' + i.key + '" data-k="pick:' + i.key + '"' + (d.keys.has(i.key) ? ' checked' : '') + ' />' +
        '<span class="row-main"><span class="row-title">' + esc(i.name) + '</span><span class="row-sub">' + esc(i.desc) + '</span></span>' + (i.value ? '<span class="row-value">' + esc(i.value) + '</span>' : '') + '</label>';
    }).join('') + '</div>' + (chosen.some(function (i) { return i.admin; }) ? uac() : ''),
      O.button('Annuler', 'close', { cls: 'btn-ghost' }) + O.button('Lancer', 'run-picked', { cls: 'btn-primary', disabled: !chosen.length }), 'wide');
  }

  O.jobBar = function (job) {
    var pct = O.jobPercent(job);
    return '<div class="bar live" role="progressbar" aria-label="Avancement" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + Math.round(pct) + '"><span style="width:' + pct.toFixed(1) + '%"></span></div>';
  };

  function progress(d) {
    var job = d.steps;
    var waiting = job.some(function (x) { return x.admin; }) && !job.some(function (x) { return x.admin && x.status !== 'pending'; });
    return frame(d.title || 'Optimisation en cours…', O.jobBar(job) + '<p class="muted job-text">' + O.jobText(job) + '</p>' +
      O.stepList(job) + (waiting ? uac() : '') + '<p class="muted">Laissez OptiPC ouvert, vous pouvez faire autre chose.</p>', O.button('Cacher', 'hide-job', { cls: 'btn-ghost' }));
  }

  function result(d) {
    if (d.error) {
      return frame('Ça n\'a pas marché', '<p>' + esc(d.error) + '</p>', O.button('Fermer', 'close', { cls: 'btn-primary' }));
    }
    var run = d.run;
    var refused = run.steps.every(function (x) { return x.status === 'cancelled'; });
    var bad = run.steps.some(function (x) { return x.status !== 'done'; });
    var reboot = run.steps.some(function (x) { return x.status === 'done' && x.reboot; });
    var title = refused ? 'Rien n\'a changé' : bad ? 'Fait en partie' : 'C\'est fait';
    return frame(title, (run.freedBytes > 0 ? '<p class="freed">' + O.bytes(run.freedBytes) + ' libérés</p>' : '') + (refused ? '<p>Vous avez répondu « Non » à Windows.</p>' : '') + O.stepList(run.steps) +
      (reboot ? '<p class="notice">' + O.icon('power', 18) + '<span>Redémarrez le PC pour finir.</span></p>' : ''),
      reboot ? O.button('Plus tard', 'close', { cls: 'btn-ghost' }) + O.button('Redémarrer', 'restart-now', { cls: 'btn-primary' }) : O.button('Fermer', 'close', { cls: 'btn-primary' }));
  }

  // Choix des téléchargements à mettre à la corbeille.
  function files(d) {
    var chosen = d.items.filter(function (i) { return d.keys.has(i.name); });
    var bytes = chosen.reduce(function (n, i) { return n + i.bytes; }, 0);
    return frame('Que voulez-vous mettre à la corbeille ?', '<p>Téléchargements de plus de 30 jours. Vous pourrez encore les récupérer tant que la corbeille n\'est pas vidée.</p><div class="pick">' +
      d.items.map(function (i) {
        return '<label class="row row-check"><input type="checkbox" data-act="pick" data-id="' + esc(i.name) + '" data-k="pick:' + esc(i.name) + '"' + (d.keys.has(i.name) ? ' checked' : '') + ' /><span class="row-main file">' + esc(i.name) + '</span><span class="row-value">' + O.bytes(i.bytes) + '</span></label>';
      }).join('') + '</div>',
      O.button(chosen.length === d.items.length ? 'Tout décocher' : 'Tout cocher', 'files-all', { cls: 'btn-ghost push' }) + O.button('Annuler', 'close', { cls: 'btn-ghost' }) +
      O.button('Mettre à la corbeille' + (bytes ? ' (' + O.bytes(bytes) + ')' : ''), 'files-go', { cls: 'btn-primary', disabled: !chosen.length }), 'wide');
  }

  O.renderDialog = function (s) {
    var d = s.dialog;
    return d ? { confirm: confirm, optimize: optimize, progress: progress, result: result, files: files, rate: keepRate }[d.type](d, s) : '';
  };
})(window.Opti);
