// Pages de l'application. Chaque fonction renvoie du HTML à partir de l'état.
// Règle : une page = une idée, un bouton principal, et le détail replié.
(function (O) {
  'use strict';
  var esc = O.esc;
  var icon = O.icon;

  function button(label, action, opts) {
    opts = opts || {};
    return (
      '<button type="button" class="btn ' + (opts.cls || 'btn-secondary') + '" data-act="' + action + '"' +
      (opts.id ? ' data-id="' + esc(opts.id) + '"' : '') + ' data-k="' + action + ':' + esc(opts.id || '') + '"' +
      (opts.disabled ? ' disabled' : '') + '>' + (opts.icon ? icon(opts.icon, 16, opts.spin ? 'spin' : '') : '') + esc(label) + '</button>'
    );
  }

  function mark(tone) {
    var name = { ok: 'ok', warn: 'warn', busy: 'spin', todo: 'dot' }[tone];
    return '<span class="mark ' + tone + '">' + icon(name, 20, tone === 'busy' ? 'spin' : '') + '</span>';
  }

  function lead(name) { return '<span class="lead">' + icon(name, 20) + '</span>'; }

  // Ligne de liste : icône, nom, une phrase, puis un seul contrôle à droite.
  function row(start, title, text, side) {
    return '<div class="row">' + start + '<span class="row-main"><span class="row-title">' + title + '</span>' + (text ? '<span class="row-sub">' + text + '</span>' : '') + '</span>' + (side || '') + '</div>';
  }

  function line(tone, name, text, side) { return row(mark(tone), esc(name), esc(text), side); }
  function value(text, tone) { return '<span class="row-value ' + (tone || '') + '">' + esc(text) + '</span>'; }
  function list(rows) { return rows ? '<div class="list">' + rows + '</div>' : ''; }

  function header(title, text, action) {
    return '<header class="page-head"><div><h1>' + esc(title) + '</h1>' + (text ? '<p>' + text + '</p>' : '') + '</div>' + (action || '') + '</header>';
  }

  // La réponse de la page, en grand, avec l'action qui va avec.
  function verdict(tone, title, text, action) {
    return '<section class="verdict">' + mark(tone) + '<div><strong>' + esc(title) + '</strong>' + (text ? '<p>' + esc(text) + '</p>' : '') + '</div>' + (action || '') + '</section>';
  }

  // Détail replié : là pour les curieux, jamais dans le chemin des autres.
  function more(s, id, label, body, force) {
    var open = force || s.opened.has(id);
    return '<button type="button" class="more" aria-expanded="' + open + '" data-act="more" data-id="' + id + '" data-k="more:' + id + '">' + icon('down', 18, 'chev' + (open ? ' up' : '')) + label + '</button>' + (open ? body : '');
  }

  function toggle(id, name, on, partial, disabled) {
    return '<button type="button" role="switch" class="switch' + (partial ? ' partial' : on ? ' on' : '') + '" aria-checked="' + (on ? 'true' : 'false') +
      '" aria-label="' + esc(name) + '" data-act="toggle" data-id="' + esc(id) + '" data-k="toggle:' + esc(id) + '"' + (disabled ? ' disabled' : '') + '><span></span></button>';
  }

  // --- Accueil ---------------------------------------------------------------

  var HEADLINES = {
    excellent: 'Votre PC va bien',
    good: 'Votre PC va plutôt bien',
    fair: 'Votre PC peut aller mieux',
    low: 'Votre PC a besoin d\'aide',
  };

  function join(words) { return words.length > 1 ? words.slice(0, -1).join(', ') + ' et ' + words[words.length - 1] : words[0] || ''; }

  // Ce que le bouton « Optimiser » va faire, en une phrase. Vide s'il n'y a rien.
  function autoText(scan) {
    var items = O.optimizeItems(scan);
    var free = O.reclaimable(scan);
    var count = function (test) { return items.filter(function (i) { return test.test(i.key); }).length; };
    var tuned = count(/^tweak:|trim-enable$/);
    return join([
      count(/^cat:/) && (free > 0 ? 'libérer ' + O.bytes(free) : 'faire un petit nettoyage'),
      tuned && 'appliquer ' + O.plural(tuned, 'réglage conseillé', 'réglages conseillés'),
      count(/check-disk$/) && 'vérifier le disque',
    ].filter(Boolean));
  }

  // Seulement ce qu'OptiPC ne peut pas faire tout seul.
  function todos(s) {
    var scan = s.scan;
    var out = [];
    var bad = O.practices(scan).filter(function (b) { return b.id !== 'trim'; });
    var u = s.updates;
    var d = scan.disk;
    if (scan.updateBusy) out.push(line('warn', 'Windows installe une mise à jour', 'Laissez le PC allumé et branché jusqu\'à la fin.'));
    if (bad.length) out.push(line('warn', bad.length > 1 ? bad.length + ' réglages à revoir' : bad[0].name, bad.length > 1 ? bad.map(function (b) { return b.name; }).slice(0, 3).join(', ') + '.' : bad[0].why, button('Voir', 'go', { id: 'practices' })));
    if (!scan.updateBusy && (scan.rebootNeeded || (u && u.rebootRequired))) out.push(line('warn', 'Redémarrer le PC', 'Pour finir d\'appliquer les changements.', button('Redémarrer', 'restart')));
    if (u && !u.rebootRequired && !u.upToDate) out.push(line('todo', 'Mettre Windows à jour', O.updateNames(O.updateGroups(u).required).join(', '), button('Ouvrir Windows', 'open', { id: O.catalog.windowsUpdateUrl, icon: 'link' })));
    if (d.freeBytes < d.totalBytes * 0.1) out.push(line('warn', 'Disque presque plein', 'Il reste ' + O.bytes(d.freeBytes) + '. Windows ralentit quand la place manque.', button('Faire de la place', 'go', { id: 'clean' })));
    if (O.diskCheck(scan).tone === 'warn') out.push(line('warn', 'Le disque a un problème', 'Copiez vos fichiers importants ailleurs, puis vérifiez-le de nouveau.', button('Vérifier', 'task', { id: 'check-disk' })));
    return out;
  }

  // Affiché seulement s'il y a un choix à faire.
  function screenRate(s) {
    var d = s.scan.display;
    if (!d || d.rates.length < 2) return '';
    return '<h2>Écran</h2>' + list(row(lead('style'), 'Fluidité de l\'image', 'Plus haut : plus fluide. Plus bas : la batterie dure plus longtemps.',
      '<span class="rates" role="group" aria-label="Fluidité de l\'image">' + d.rates.map(function (r) {
        return '<button type="button" data-act="rate" data-id="' + r + '" data-k="rate:' + r + '" aria-pressed="' + (r === d.current) + '"' + (s.busy ? ' disabled' : '') + '>' + r + ' Hz</button>';
      }).join('') + '</span>'));
  }

  function scoreRing(score) {
    var length = 2 * Math.PI * 70;
    return '<div class="score ' + score.level + '" role="img" aria-label="Note : ' + score.total + ' sur 100"><svg width="164" height="164" viewBox="0 0 164 164" aria-hidden="true"><circle cx="82" cy="82" r="70" class="ring" />' +
      '<circle cx="82" cy="82" r="70" class="ring-value" stroke-dasharray="' + (length * score.total / 100).toFixed(1) + ' ' + length.toFixed(1) + '" /></svg>' +
      '<span class="score-num">' + score.total + '</span><span class="score-max">sur 100</span></div>';
  }

  function home(s) {
    var scan = s.scan;
    var last = scan.stats.lastRunAt;
    var score = O.score(s);
    var list_ = todos(s);
    var auto = autoText(scan);
    var fine = join([
      !O.practices(scan).length && 'protection', O.updateStatus(s).tone === 'ok' && 'mises à jour', 'nettoyage', O.diskCheck(scan).tone === 'ok' && 'disque',
    ].filter(Boolean));
    var checking = s.scanning && !s.quiet;
    return (
      '<section class="hero">' + scoreRing(score) + '<h1>' + HEADLINES[score.level] + '</h1>' +
      '<p>' + (auto ? 'OptiPC peut ' + auto + '.' : list_.length ? 'Il reste ' + (list_.length > 1 ? list_.length + ' choses' : 'une chose') + ' à faire de votre côté.' : fine.charAt(0).toUpperCase() + fine.slice(1) + ' : tout est bon.') + '</p>' +
      (auto ? button('Optimiser mon PC', 'optimize', { cls: 'btn-primary btn-lg' }) : button(checking ? 'Vérification…' : 'Vérifier de nouveau', 'rescan', { cls: 'btn-secondary btn-lg', icon: 'update', spin: checking, disabled: checking })) +
      '<small>' + (last ? 'Dernière optimisation : ' + O.when(last) : 'Pas encore d\'optimisation') + (scan.history.length ? button('Voir l\'historique', 'go', { id: 'history', cls: 'btn-link' }) : '') + '</small></section>' +
      (list_.length ? '<h2>À faire</h2>' + list(list_.join('')) : '') + screenRate(s)
    );
  }

  // --- Nettoyage ---------------------------------------------------------------

  function clean(s) {
    var scan = s.scan;
    var d = scan.disk;
    var cats = O.categories(scan);
    var free = O.reclaimable(scan);
    var chosen = cats.filter(function (c) { return s.selected.has(c.id); });
    var part = function (n) { return d.totalBytes ? 100 * n / d.totalBytes : 0; };
    var key = function (cls, name, n) { return '<li><i class="' + cls + '"></i>' + name + ' <strong>' + O.bytes(n) + '</strong></li>'; };

    var rows = cats.map(function (c) {
      return '<label class="row row-check"><input type="checkbox" data-act="select" data-id="' + c.id + '" data-k="select:' + c.id + '"' + (s.selected.has(c.id) ? ' checked' : '') + ' />' +
        '<span class="row-main"><span class="row-title">' + esc(c.def.name) + '</span><span class="row-sub">' + esc(c.def.description) + '</span></span>' +
        '<span class="row-side">' + value(c.unknown ? 'Taille inconnue' : c.dirty ? O.bytes(c.bytes) : 'Propre', c.dirty || c.unknown ? '' : 'ok') + (c.last ? '<span class="row-date">Nettoyé le ' + O.date(c.last.at) + '</span>' : '') + '</span></label>';
    }).join('');

    var manual = {};
    O.manual(scan).forEach(function (m) { manual[m.id] = m; });
    var bin = manual['recycle-bin'];
    var old = manual.downloads;
    var files = s.bigFiles;

    return (
      header('Nettoyage', 'Vos documents, vos photos et vos mots de passe ne bougent pas.') +
      '<section class="space"><div class="space-top">' + (chosen.length ? '' : mark('ok')) + '<strong>' + (free ? O.bytes(free) + ' à nettoyer' : chosen.length ? 'Un petit nettoyage est possible' : 'Tout est propre') + '</strong>' +
      (chosen.length ? button('Nettoyer', 'clean', { cls: 'btn-primary btn-lg' }) : '') + '</div>' +
      '<div class="parts" aria-hidden="true"><span class="used" style="width:' + part(d.usedBytes - free).toFixed(2) + '%"></span>' + (free ? '<span class="dirty" style="width:' + Math.max(1, part(free)).toFixed(2) + '%"></span>' : '') + '</div>' +
      '<ul>' + key('used', 'Utilisé', d.usedBytes - free) + (free ? key('dirty', 'À nettoyer', free) : '') + key('free', 'Libre', d.freeBytes) + '</ul></section>' +
      more(s, 'clean', 'Choisir quoi nettoyer', list(rows)) +

      '<h2>Faire plus de place</h2>' + list(
        row(lead('clean'), 'Corbeille', bin.files ? O.plural(bin.files, 'élément') + ', ' + O.bytes(bin.bytes) + '.' : '', bin.files ? button('Vider', 'manual', { id: 'recycle-bin' }) : value('Vide', 'ok')) +
        row(lead('downloads'), 'Vieux téléchargements', old.files ? O.plural(old.files, 'fichier') + ' de plus de 30 jours, ' + O.bytes(old.bytes) + '.' : 'Ceux de plus de 30 jours.', old.files ? button('Choisir', 'manual', { id: 'downloads' }) : value('Aucun', 'ok')) +
        row(lead('files'), 'Gros fichiers', 'Montre vos fichiers les plus lourds. OptiPC ne supprime rien.', button(s.bigBusy ? 'Recherche…' : files ? 'Chercher de nouveau' : 'Chercher', 'big-files', { icon: s.bigBusy ? 'spin' : '', spin: s.bigBusy, disabled: s.bigBusy })) +
        (files ? files.length ? files.map(function (f, i) {
          return row('', '<span class="file">' + esc(f.name) + '</span>', '<span class="file">' + esc(f.folder === '.' ? 'Dossier personnel' : f.folder) + '</span>', value(O.bytes(f.bytes)) + button('Afficher', 'reveal', { id: String(i), cls: 'btn-link' }));
        }).join('') : '<p class="list-empty">Aucun gros fichier.</p>' : ''))
    );
  }

  // --- Applis --------------------------------------------------------------------

  function memory(s) {
    var m = s.memory;
    if (!m) return list(row(lead('memory'), s.memoryBusy ? 'Mesure en cours…' : 'Mémoire', '', button(s.memoryBusy ? 'Mesure…' : 'Mesurer', 'memory', { icon: s.memoryBusy ? 'spin' : '', spin: s.memoryBusy, disabled: s.memoryBusy })));
    var pct = Math.round(100 * (m.totalBytes - m.freeBytes) / m.totalBytes);
    var rows = m.apps.map(function (a) {
      return { name: /webview2/i.test(a.name) ? 'Fenêtres d\'autres applis' : /SecurityApp$/.test(a.name) ? 'Sécurité Windows' : a.name, bytes: a.bytes, cpu: a.cpu, app: true };
    });
    rows.push({ name: 'OptiPC', bytes: m.ownBytes, cpu: 0 }, { name: 'Windows', bytes: m.systemBytes, cpu: m.systemCpu });
    rows.sort(function (a, b) { return b.bytes - a.bytes; });
    var most = rows[0].bytes;
    rows = rows.filter(function (a, i) { return i < 5 || a.cpu >= 25; });
    var biggest = rows.find(function (a) { return a.app; });
    var advice = 'Il reste ' + O.bytes(m.freeBytes) + ' sur ' + O.bytes(m.totalBytes) + '.' + (pct >= 75 && biggest ? ' Pour en libérer, fermez ' + biggest.name + ' si vous ne vous en servez pas.' : '');
    return list(row(mark(pct >= 75 ? 'todo' : 'ok'), pct >= 90 ? 'Mémoire presque pleine' : pct >= 75 ? 'Mémoire un peu juste' : 'Assez de mémoire', esc(advice),
      button(s.memoryBusy ? 'Mesure…' : 'Actualiser', 'memory', { cls: 'btn-link', disabled: s.memoryBusy })) +
      rows.map(function (a) {
        return '<div class="row thin"><span class="mem-name">' + esc(a.name) + (a.cpu >= 25 ? '<span class="tag">Travaille beaucoup</span>' : '') + '</span><span class="bar"><span style="width:' + Math.max(2, Math.round((100 * a.bytes) / most)) + '%"></span></span>' + value(O.bytes(a.bytes)) + '</div>';
      }).join(''));
  }

  function startup(s) {
    var apps = O.startupApps(s.scan);
    return header('Applis', 'Moins il y en a d\'ouvertes, plus le PC est rapide.', button('Désinstaller une appli', 'open', { id: O.catalog.appsUrl, icon: 'link' })) +
      '<h2 class="first">Ouvertes en ce moment</h2>' + memory(s) +
      '<h2>S\'ouvrent toutes seules au démarrage</h2><p class="hint">Éteignez celles dont vous n\'avez pas besoin tout de suite. Elles restent installées.</p>' +
      (apps.length ? list(apps.map(function (a) {
        var off = a.protected && !a.enabled;
        return row(off ? mark('warn') : lead(a.protected ? 'shield' : 'app'), esc(a.name), off ? 'À rallumer : sinon, vous pouvez manquer les alertes de l\'antivirus.' : a.protected ? 'Protège le PC, reste toujours allumée.' : '',
          toggle(a.id, 'Ouvrir ' + a.name + ' au démarrage', a.enabled, false, s.busy || (a.protected && a.enabled)));
      }).join('')) : list('<p class="list-empty">Aucune.</p>'));
  }

  // --- Mises à jour --------------------------------------------------------------

  function update(s) {
    var scan = s.scan;
    var u = s.updates;
    var st = O.updateStatus(s);
    var g = O.updateGroups(u);
    var soft = O.catalog.gpuSoftware[scan.gpu.vendor];
    var cpp = O.visualCpp(s);
    // « À jour » pour un pilote ou le BIOS : Windows ne propose rien de plus récent.
    var state = function (items) { return !u ? value('Pas encore vérifié') : items.length ? value('Mise à jour facultative') : value('À jour', 'ok'); };
    var open = button('Ouvrir Windows', 'open', { id: O.catalog.windowsUpdateUrl, cls: 'btn-primary btn-lg', icon: 'link' });
    return (
      header('Mises à jour', O.checkedText(s), button(s.updatesBusy ? 'Recherche…' : 'Vérifier', 'check-updates', { icon: 'update', spin: s.updatesBusy, disabled: s.updatesBusy })) +
      (st.tone === 'ok' ? verdict('ok', 'Windows est à jour', 'Rien à faire.')
        : st.tone === 'warn' && u ? verdict('warn', 'Redémarrez le PC', 'Les mises à jour sont prêtes, il ne manque que ça.', button('Redémarrer', 'restart', { cls: 'btn-primary btn-lg' }))
        : u ? verdict('todo', O.plural(g.required.length, 'mise', 'mises') + ' à jour à installer', O.updateNames(g.required).join(', '), open)
        : verdict(st.tone, st.label, st.detail || '')) +
      (s.updatesError && u ? '<p class="note">La dernière vérification a échoué : ' + esc(s.updatesError) + '</p>' : '') +
      '<h2>Le reste du PC</h2>' + list(
        (scan.gpu.name ? row(lead('gpu'), 'Pilote graphique', 'Fait marcher l\'écran et les jeux.', (soft ? button('Site ' + { amd: 'AMD', nvidia: 'NVIDIA', intel: 'Intel' }[scan.gpu.vendor], 'open', { id: soft.url, cls: 'btn-link' }) : '') + state(g.graphics)) : '') +
        row(lead('board'), 'BIOS', 'Démarre le PC, juste avant Windows.', state(g.firmware)) +
        row(lead('package'), 'Visual C++', 'Utilisé par beaucoup de jeux et de logiciels.', cpp.action ? button(cpp.action, 'task', { id: 'install-vcredist' }) : value(cpp.label, cpp.tone)) +
        (g.automatic.length ? row(lead('shield'), 'Antivirus', 'Windows l\'installe tout seul dans la journée.', value('Bientôt')) : '') +
        (g.optional.length ? row(lead('download'), 'Mises à jour facultatives', 'Utiles seulement si un appareil marche mal.', button('Voir', 'open', { id: O.catalog.optionalUpdatesUrl, icon: 'link' })) : ''))
    );
  }

  // --- Options -------------------------------------------------------------------

  function options(s) {
    var power = O.power(s.scan);
    var rowOf = function (t) {
      var on = t.id === 'acperf' ? power.on : t.state === 'on';
      var text = t.id === 'acperf' && power.avoid ? 'Déconseillé ici : ' + power.reason + '.' : t.state === 'partial' ? 'Fait en partie : cliquez pour finir.' : t.def.description;
      // Réglage que Windows garde pour lui : OptiPC montre l'état et ouvre la bonne page.
      var control = t.def.manual && !s.scan.widgetsPolicy ? (on ? value('Fait', 'ok') : button('Ouvrir Windows', 'open', { id: O.catalog.taskbarUrl, icon: 'link' })) : toggle(t.id, t.def.name, on, t.state === 'partial', s.busy);
      return row(lead(O.ROW_ICONS[t.id]), esc(t.def.name) + (t.def.optional || on ? '' : '<span class="tag good">Conseillé</span>'), esc(text), control);
    };
    var group = function (theme) {
      return list(O.tweaks(s.scan).filter(function (t) { return t.def.theme === theme && (t.id === 'acperf' ? power : t.state !== 'na'); }).map(rowOf).join(''));
    };
    return header('Options', (O.xp() ? 'Coché' : 'Bleu') + ' : c\'est activé. Tout peut être remis comme avant.') +
      '<h2 class="first">Pour un PC plus rapide</h2>' + group('speed') + '<h2>Pour un Windows plus calme</h2>' + group('calm');
  }

  // --- Erreurs à éviter ------------------------------------------------------------

  // D'abord ce qui est à corriger, s'il y en a. Puis les règles : quoi ne pas faire, pourquoi, et où en est ce PC.
  function practices(s) {
    var scan = s.scan;
    var bad = O.practices(scan);
    var has = function (ids) { return bad.some(function (x) { return ids.indexOf(x.id) >= 0; }); };
    var zip = O.compression(scan);
    var power = O.power(scan);
    var risky = !!(power && power.on && power.avoid);

    var problems = bad.map(function (x) {
      var full = x.id === 'drive' && !zip.room;
      var fix = full ? button('Faire de la place', 'go', { id: 'clean' }) : x.fix ? button(x.label || 'Corriger', 'fix', { id: x.id, cls: 'btn-primary', disabled: s.busy })
        : x.open ? button('Ouvrir Windows', 'open', { id: x.open, cls: 'btn-primary', icon: 'link' }) : '';
      return row(mark('warn'), esc(x.name), esc(full ? 'Pas assez de place pour décompresser : libérez d\'abord de l\'espace.' : x.why) +
        (x.steps ? '<ol>' + x.steps.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ol>' : '') + (x.how ? ' ' + esc(x.how) : ''), fix);
    }).join('') + (risky ? line('warn', 'Mode performance activé', 'Ici, ' + power.reason + ' : il ajoute de la chaleur et du bruit, presque sans gain.', button('Désactiver', 'fix', { id: 'power', cls: 'btn-primary', disabled: s.busy })) : '');

    var good = '<span class="row-value ok good">' + icon('check', 16) + 'C\'est bon</span>';
    var rule = function (name, title, why, broken, side) { return broken ? '' : row(lead(name), esc(title), esc(why), side || good); };
    return header('Erreurs à éviter', 'Des conseils qu\'on lit partout, mais qui ralentissent ou fragilisent le PC.') +
      (problems ? '<h2 class="first">À corriger sur votre PC</h2>' + list(problems) : verdict('ok', 'Aucune erreur sur votre PC', 'Vous n\'avez rien à faire.')) +
      '<h2>Les règles à retenir</h2>' + list(
        // Sans compression, le bouton refait une vérification poussée au lieu de proposer une action inutile.
        rule('drive', 'Ne compressez pas le disque', zip.unknown ? 'Windows n\'a pas laissé lire le disque.' : 'Vérifié : le vôtre n\'est pas compressé.', has(['drive']),
          zip.unknown ? button('Décompresser', 'task', { id: 'uncompress-drive', disabled: s.busy || !zip.room })
            : button(s.zipBusy ? 'Vérification…' : 'Revérifier', 'zip-check', { cls: 'btn-link', disabled: s.zipBusy }) + good) +
        rule('shield', 'Ne coupez pas l\'antivirus ni le pare-feu', 'Sans eux, le PC n\'est plus protégé.', has(['antivirus', 'firewall', 'security-app'])) +
        rule('update', 'Ne bloquez pas les mises à jour de Windows', 'Elles corrigent les failles de sécurité.', has(['updates'])) +
        rule('battery', 'Ne coupez pas la veille prolongée', 'Elle garde votre travail si la batterie se vide.', !scan.battery || has(['hibernate'])) +
        rule('zap', 'Ne gardez pas le mode performance si le PC chauffe', 'Il le ferait chauffer encore plus.', !power || risky) +
        rule('power', 'N\'éteignez pas le PC pendant une mise à jour', 'Ne le débranchez pas non plus : Windows pourrait ne plus démarrer.', false, scan.updateBusy ? value('En ce moment', 'warn') : ' '));
  }

  // --- Style Windows ---------------------------------------------------------------

  var REDO = {
    retrobar: 'La barre de Windows 11 peut encore apparaître au démarrage : cliquez sur Corriger.',
    arrows: 'Des carrés noirs sur les raccourcis ? Cliquez sur Réparer.',
  };

  // Petit bureau dessiné selon les parties activées. Dessin maison, pour se faire une idée.
  function preview(on) {
    var xp = on.wallpaper;
    var icons = [16, 58, 100].map(function (y, i) {
      var shape = on.icons
        ? ['<path d="M20 4h9l3 4h15v20H20z" fill="#e9b93f"/><path d="M20 11h27l-4 17H20z" fill="#ffdf7a"/>', '<rect x="20" y="3" width="28" height="20" rx="2" fill="#dfe7f3"/><rect x="23" y="6" width="22" height="14" fill="#3f86e8"/><path d="M29 23h10l3 5H26z" fill="#b9c6da"/>', '<path d="M22 8h24l-3 21H25z" fill="#cfe0ee"/><path d="M20 5h28v4H20z" fill="#eef5fb"/><path d="M29 13l1 11M34 13v11M39 13l-1 11" stroke="#7fa0bd" stroke-width="2"/>'][i]
        : '<rect x="21" y="3" width="26" height="26" rx="6" fill="' + ['#f2c14e', '#4d9de0', '#9fb3c8'][i] + '"/>';
      return '<g transform="translate(0 ' + y + ')">' + shape + (on.arrows ? '' : '<rect x="18" y="20" width="10" height="10" fill="#fff"/><path d="M21 28v-3q0-2 4-2m-2-2 2 2-2 2" fill="none" stroke="#1d5fc4" stroke-width="1.4"/>') +
        (on.shadows ? '<rect x="19" y="34" width="32" height="4" rx="1" fill="#0b2c5a" opacity=".6"/>' : '') + '<rect x="18" y="33" width="32" height="4" rx="1" fill="#fff"/></g>';
    }).join('');
    return '<svg class="preview" viewBox="0 0 320 180" role="img" aria-label="Aperçu du bureau avec les parties activées"><defs>' +
      '<linearGradient id="pv-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + (xp ? '#3a7bd5' : '#16305c') + '"/><stop offset="1" stop-color="' + (xp ? '#c4e2f8' : '#4777bd') + '"/></linearGradient>' +
      '<linearGradient id="pv-bar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4a8ff5"/><stop offset=".2" stop-color="#2a65dc"/><stop offset="1" stop-color="#1b46ad"/></linearGradient></defs>' +
      '<rect width="320" height="180" fill="url(#pv-sky)"/>' +
      (xp ? '<g fill="#fff" opacity=".85"><ellipse cx="238" cy="40" rx="34" ry="9"/><ellipse cx="258" cy="33" rx="20" ry="9"/><ellipse cx="120" cy="66" rx="26" ry="7"/><ellipse cx="108" cy="60" rx="14" ry="7"/></g>' : '<path d="M70 180C120 90 200 130 320 40V180Z" fill="#7fa9e6" opacity=".35"/>') + icons +
      '<g transform="translate(150 52)"><rect width="130" height="78" rx="' + (on.colors ? 3 : 7) + '" fill="' + (on.colors ? '#fff' : '#20262f') + '"/><path d="M0 ' + (on.colors ? '3a3 3 0 0 1 3-3h124a3 3 0 0 1 3 3v13H0z" fill="#1c5fd6"' : '7a7 7 0 0 1 7-7h116a7 7 0 0 1 7 7v9H0z" fill="#2b323d"') + '/>' +
      '<rect x="8" y="6" width="34" height="4" rx="1" fill="#fff" opacity=".9"/><rect x="116" y="4" width="9" height="8" rx="1.5" fill="' + (on.colors ? '#e0533a' : '#414b59') + '"/>' +
      '<g fill="' + (on.colors ? '#c9d6ea' : '#414b59') + '"><rect x="10" y="26" width="80" height="5" rx="1"/><rect x="10" y="38" width="104" height="5" rx="1"/><rect x="10" y="50" width="62" height="5" rx="1"/></g></g>' +
      (on.retrobar ? '<rect y="162" width="320" height="18" fill="url(#pv-bar)"/><path d="M0 162h48q8 9 0 18H0z" fill="#3f9a3a"/><rect x="10" y="169" width="28" height="4" rx="1" fill="#fff"/><rect x="62" y="165" width="66" height="12" rx="2" fill="#5b9bf8"/><rect x="262" y="162" width="58" height="18" fill="#2b9be6"/><rect x="292" y="169" width="20" height="4" rx="1" fill="#fff"/>'
        : '<rect y="162" width="320" height="18" fill="' + (on.colors ? '#e9eef6' : '#1b212b') + '"/><g fill="' + (on.colors ? '#7d93b3' : '#7f91aa') + '"><rect x="126" y="166" width="10" height="10" rx="2"/><rect x="142" y="166" width="10" height="10" rx="2"/><rect x="158" y="166" width="10" height="10" rx="2"/><rect x="174" y="166" width="10" height="10" rx="2"/></g>') + '</svg>';
  }

  function look(s) {
    var st = s.style;
    var head = header('Style Windows', 'Un bonus : l\'allure de Windows XP, sans effet sur la vitesse.');
    if (!st) return head + '<div class="empty">' + (s.styleError ? '<strong>Indisponible</strong><p>' + esc(s.styleError) + '</p>' : icon('spin', 24, 'spin')) + '</div>';
    var on = O.STYLE.filter(function (p) { return st.parts[p.id]; }).length;
    var full = on === O.STYLE.length;
    return head +
      '<section class="verdict style-card">' + preview(st.parts) + '<div><strong>' + (full ? 'Style XP activé' : on ? 'Activé en partie' : 'Style XP désactivé') + '</strong><p>' +
      (on ? 'Désactiver remet tout comme avant.' : 'S\'annule en un clic.') + '</p><div class="actions">' +
      (full ? '' : button(st.redo.length ? 'Corriger' : on ? 'Compléter' : 'Activer', 'style-on', { cls: 'btn-primary', disabled: s.busy })) + (on ? button('Désactiver', 'style-off', { disabled: s.busy }) : '') + '</div></div></section>' +
      more(s, 'parts', 'Choisir partie par partie', list(O.STYLE.map(function (p) {
        var redo = st.redo.indexOf(p.id) >= 0;
        return row(redo ? mark('todo') : lead(O.ROW_ICONS[p.id]), esc(p.name), esc(redo ? REDO[p.id] : (p.id === 'wallpaper' && st.ownImage ? p.own : p.desc) + (p.id === 'retrobar' && !st.installed ? ' Appli gratuite à télécharger.' : '')),
          (p.id === 'arrows' && (st.parts.arrows || redo) ? button('Réparer', 'arrows-repair', { cls: 'btn-link', disabled: s.busy }) : '') +
          (p.id === 'wallpaper' ? button('Choisir une image', 'style-image', { cls: 'btn-link', disabled: s.busy }) : '') + toggle('style:' + p.id, p.name, st.parts[p.id], redo, s.busy));
      }).join('')), st.redo.length > 0);
  }

  // --- Historique ------------------------------------------------------------------

  // Un nettoyage ou un réglage réussi se passe d'explication.
  function quiet(x) { return x.status === 'done' && (x.kind === 'tweak' || (x.kind === 'clean' && x.freedBytes > 0)); }

  O.stepList = function (steps) {
    return '<ul class="steps">' + steps.map(function (x) {
      var ic = { done: 'ok', error: 'error', cancelled: 'cancel', running: 'spin' }[x.status] || 'dot';
      return '<li class="' + x.status + '">' + icon(ic, 18, x.status === 'running' ? 'spin' : '') + '<span class="step-main"><span>' + esc(x.label) + '</span>' +
        (x.message && !quiet(x) ? '<small>' + esc(x.message) + '</small>' : '') + '</span>' +
        (x.freedBytes > 0 ? '<span class="step-bytes">' + O.bytes(x.freedBytes) + '</span>' : '') + '</li>';
    }).join('') + '</ul>';
  };

  function runIcon(e) {
    var x = e.steps[0] || {};
    return x.kind === 'style' ? 'style' : x.kind === 'clean' || /^clean-/.test(x.id) ? 'clean' : /^app:/.test(x.id) ? 'power' : x.kind === 'admin' ? 'drive' : 'tune';
  }

  // Les noms de ce qui a été fait, plutôt que « 6 actions ».
  function runTitle(e) {
    if (e.steps.length > 1 && e.steps.every(function (x) { return x.kind === 'style'; })) return e.title;
    var names = e.steps.map(function (x) {
      if (x.kind === 'style') return x.label + (x.on ? ' : activé' : ' : désactivé');
      if (/^app:/.test(x.id)) return O.appName(x.id.split(':').slice(2).join(':')) + (x.on ? ' ne se lance plus avec Windows' : ' se lance avec Windows');
      return x.label + (x.on === false ? ' : annulé' : '');
    });
    return names.length > 3 ? names.slice(0, 2).join(', ') + ' et ' + (names.length - 2) + ' autres' : names.join(', ') || e.title;
  }

  function history(s) {
    var h = s.scan.history;
    var back = '<button type="button" class="more back" data-act="go" data-id="home" data-k="go:home">' + icon('left', 18) + 'Accueil</button>';
    if (!h.length) return back + header('Historique', '') + list('<p class="list-empty">Rien pour le moment.</p>');
    var days = [];
    h.forEach(function (e) {
      var day = O.date(e.startedAt);
      if (!days.length || days[days.length - 1].name !== day) days.push({ name: day, runs: [] });
      days[days.length - 1].runs.push(e);
    });
    return back + header('Historique', O.bytes(s.scan.stats.totalFreedBytes) + ' libérés au total.', button('Effacer', 'clear-history', { cls: 'btn-link' })) +
      days.map(function (d, i) {
        return '<h2' + (i ? '' : ' class="first"') + '>' + d.name + '</h2>' + list(d.runs.map(function (e) {
          var open = s.openRuns.has(e.id);
          var bad = e.steps.filter(function (x) { return x.status !== 'done'; }).length;
          return '<div class="run"><button type="button" class="row row-link" aria-expanded="' + open + '" data-act="run" data-id="' + esc(e.id) + '" data-k="run:' + esc(e.id) + '">' + lead(runIcon(e)) +
            '<span class="row-main"><span class="row-title">' + esc(runTitle(e)) + '</span><span class="row-sub">' + O.time(e.startedAt) + (bad ? ', ' + (bad === e.steps.length ? 'pas fait' : 'fait en partie') : '') + '</span></span>' +
            value(e.freedBytes > 0 ? O.bytes(e.freedBytes) : '') + icon('down', 18, 'chev' + (open ? ' up' : '')) + '</button>' + (open ? O.stepList(e.steps) : '') + '</div>';
        }).join(''));
      }).join('');
  }

  O.PAGES = {
    home: { name: 'Accueil', icon: 'home', render: home },
    clean: { name: 'Nettoyage', icon: 'clean', render: clean },
    startup: { name: 'Applis', icon: 'apps', render: startup },
    update: { name: 'Mises à jour', icon: 'update', render: update },
    options: { name: 'Options', icon: 'tune', render: options, group: true },
    practices: { name: 'Erreurs à éviter', icon: 'warn', render: practices },
    pc: { name: 'Mon PC', icon: 'laptop', render: function (s) { return O.pcPage(s, O.ui); }, group: true },
    look: { name: 'Style Windows', icon: 'palette', render: look },
    history: { render: history, parent: 'home' },
  };

  function job(s) {
    var now = s.job.find(function (x) { return x.status === 'running'; });
    return '<div class="job"><span>' + icon('spin', 16, 'spin') + esc(now ? now.label : 'Opération en cours') + '</span>' + O.jobBar(s.job) + '<span class="job-text">' + O.jobText(s.job) + '</span>' + button('Afficher', 'show-job') + '</div>';
  }

  O.renderNav = function (s) {
    var here = O.PAGES[s.page].parent || s.page;
    var count = function (n) { return n ? '<span class="nav-warn">' + n + '</span>' : ''; };
    return Object.keys(O.PAGES).filter(function (id) { return O.PAGES[id].name; }).map(function (id) {
      var p = O.PAGES[id];
      var hint = '';
      if (s.scan && id === 'clean' && O.reclaimable(s.scan) > 0) hint = O.bytes(O.reclaimable(s.scan));
      if (s.scan && id === 'practices') hint = count(O.practices(s.scan).length + (O.power(s.scan) && O.power(s.scan).on && O.power(s.scan).avoid ? 1 : 0));
      if (s.scan && id === 'pc' && s.hardware) hint = count(O.pcAdvice(s.hardware, s.scan).length);
      if (id === 'update' && s.updates) hint = s.updates.upToDate ? icon('check', 15, 'nav-ok') : count(O.updateGroups(s.updates).required.length || '!');
      return '<button type="button" class="nav-item" data-act="go" data-id="' + id + '" data-k="nav:' + id + '"' + (p.group ? ' data-group' : '') + (here === id ? ' aria-current="page"' : '') + '>' +
        icon(p.icon, 18) + '<span>' + p.name + '</span><span class="nav-hint">' + hint + '</span></button>';
    }).join('') +
      '<div class="nav-foot">' + (s.job && !(s.dialog && s.dialog.type === 'progress') ? job(s) : '') +
      (s.version ? '<span>OptiPC ' + esc(s.version) + '</span>' : '') + '</div>';
  };

  O.button = button;
  O.ui = { header: header, line: line, list: list, row: row, lead: lead, mark: mark, more: more, value: value, verdict: verdict, button: button };
})(window.Opti);
