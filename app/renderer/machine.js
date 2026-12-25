// Page « Mon PC » : matériel, batterie, stabilité, connexion et rapport.
(function (O) {
  'use strict';

  var esc = O.esc;
  var GB = 1073741824;
  var RAM_TYPES = { 20: 'DDR', 21: 'DDR2', 24: 'DDR3', 26: 'DDR4', 27: 'LPDDR', 28: 'LPDDR2', 29: 'LPDDR3', 30: 'LPDDR4', 34: 'DDR5', 35: 'LPDDR5' };

  function list(v) { return Array.isArray(v) ? v : v ? [v] : []; }
  function whole(bytes) { return Math.round(bytes / GB) + ' Go'; }
  // Les disques se vendent en Go décimaux : 512 Go, 1 To.
  function sold(bytes) { return bytes >= 1e12 ? (bytes / 1e12).toFixed(1).replace('.0', '').replace('.', ',') + ' To' : Math.round(bytes / 1e9) + ' Go'; }

  O.tidyHardware = function (h) {
    h.gpus = list(h.gpus);
    h.disks = list(h.disks);
    h.ram = h.ram || {};
    h.ram.sticks = list(h.ram.sticks);
    h.stability = h.stability || { readable: false };
    h.stability.apps = list(h.stability.apps);
    return h;
  };

  function ramTotal(h, scan) {
    return h.ram.sticks.reduce(function (n, x) { return n + x.bytes; }, 0) || scan.device.ramPhysicalBytes || scan.device.ramTotalBytes;
  }

  // Mémoire soudée : LPDDR, ou « rangée de puces » annoncée par le PC.
  function soldered(h) {
    return h.ram.sticks.some(function (x) { return /^LPDDR/.test(RAM_TYPES[x.type] || '') || x.form === 11; });
  }

  function isHdd(d) { return d.media === 'HDD'; }

  function batteryHealth(h) {
    var b = h.battery;
    return b && b.design > 0 && b.full > 0 ? Math.min(100, Math.round(100 * b.full / b.design)) : null;
  }

  // Du plus grave au moins grave. Vide si tout va bien.
  O.pcAdvice = function (h, scan) {
    var out = [];
    var st = h.stability;
    var add = function (name, text, page) { out.push({ name: name, text: text, page: page }); };
    if (h.disks.some(function (d) { return d.health && d.health !== 'Healthy' && d.health !== 'Unknown'; })) add('Un disque signale un problème', 'Copiez vos fichiers importants ailleurs dès maintenant, puis faites vérifier le disque.');
    if (st.diskErrors) add(O.plural(st.diskErrors, 'erreur') + ' sur le disque de Windows en 30 jours', 'Gardez une copie de vos fichiers, puis vérifiez le disque.');
    if (st.blueScreens) add(O.plural(st.blueScreens, 'écran bleu', 'écrans bleus') + ' en 30 jours', 'Installez les mises à jour. Si ça continue, une barrette de mémoire ou un pilote peut être en cause.', 'update');
    if (st.powerLoss >= 3) add(st.powerLoss + ' arrêts brutaux en 30 jours', 'Le PC s\'est coupé sans s\'éteindre normalement : batterie vide, prise débranchée, surchauffe ou blocage.');
    if (scan.os && /Windows 10/.test(scan.os.caption)) add('Windows 10 n\'est plus pris en charge', 'Passez à Windows 11 si ce PC le permet.', 'update');
    if (h.disks.some(function (d) { return d.system && isHdd(d); })) add('Windows est sur un disque dur classique', 'Le remplacer par un SSD est ce qui accélère le plus un PC lent.');
    var total = ramTotal(h, scan);
    if (total < 7.5 * GB) {
      add('Seulement ' + whole(total) + ' de mémoire', soldered(h) ? 'Elle semble soudée, donc pas remplaçable. Gardez peu d\'applis et d\'onglets ouverts.'
        : h.ram.slots > h.ram.sticks.length ? 'Un emplacement paraît libre : ajouter une barrette aiderait beaucoup.' : 'Des barrettes plus grandes aideraient beaucoup.', 'startup');
    }
    var health = batteryHealth(h);
    if (health !== null && health < 60) add('Batterie usée', 'Elle ne garde plus que ' + health + ' % de sa capacité d\'origine. La remplacer redonnerait de l\'autonomie.');
    // Un composant de Windows se relance tout seul et ne se réinstalle pas : rien à conseiller.
    var bad = st.apps.filter(function (a) { return a.count >= 5 && !a.windows; })[0];
    if (bad) add(bad.name + ' plante souvent', bad.count + ' fois en 30 jours. Mettez cette appli à jour ou réinstallez-la.');
    return out;
  };

  // Où se trouve le problème de connexion, en une phrase.
  O.networkVerdict = function (n) {
    var box = n.gateway;
    var net = n.internet || { loss: 100, ms: 0 };
    var wifi = n.type === 'wifi';
    if (!n.type) return { tone: 'warn', name: 'Aucune connexion', text: 'Activez le Wi-Fi ou branchez un câble réseau.' };
    if (n.portal) return { tone: 'todo', name: 'Page de connexion à ouvrir', text: 'Ce réseau demande de s\'identifier : ouvrez votre navigateur.' };
    // Une box qui ne répond pas du tout au test est souvent réglée ainsi : on ne juge que les réponses partielles.
    var weak = box && box.loss < 100 && (box.loss >= 15 || box.ms > 40);
    if (weak) return { tone: 'warn', name: wifi ? 'Wi-Fi trop faible' : 'Liaison avec la box instable', text: wifi ? 'Le problème est entre le PC et la box : rapprochez-vous ou branchez un câble.' : 'Vérifiez le câble réseau, puis redémarrez la box.' };
    if (!n.web && n.dnsMs < 0 && net.loss < 100) return { tone: 'warn', name: 'Les adresses des sites ne répondent pas (DNS)', text: 'Redémarrez la box. Sinon, réessayez plus tard ou avec un autre réseau.' };
    if (!n.web) return { tone: 'warn', name: 'Pas d\'accès à Internet', text: 'Le PC est bien relié au réseau, mais pas à Internet. Redémarrez la box.' };
    if (net.loss < 100 && (net.loss >= 10 || net.ms > 150)) return { tone: 'todo', name: 'Internet lent ou instable', text: 'La liaison avec la box est bonne : le problème vient d\'Internet ou d\'un téléchargement en cours.' };
    return { tone: 'ok', name: 'Connexion en bon état', text: net.loss === 100 ? 'Internet fonctionne. Ce réseau bloque la mesure du délai.' : 'Rapide à répondre et sans coupure.' };
  };

  function pingText(p) { return !p || p.loss === 100 ? 'Pas de réponse au test' : p.ms + ' ms' + (p.loss ? ', ' + p.loss + ' % de pertes' : ', aucune perte'); }

  function networkRows(n) {
    var rows = [['Type', { wifi: 'Wi-Fi', ethernet: 'Câble réseau', other: 'Autre' }[n.type] + (n.linkMbps ? ', ' + n.linkMbps + ' Mbit/s maximum avec la box' : '')]];
    if (n.gateway) rows.push(['Délai jusqu\'à la box', pingText(n.gateway)]);
    rows.push(['Délai jusqu\'à Internet', pingText(n.internet) + (n.internet && n.internet.loss < 100 && n.internet.jitter > 30 ? ', irrégulier' : '')]);
    rows.push(['Adresses des sites (DNS)', n.dnsMs < 0 ? 'Pas de réponse' : n.dnsMs + ' ms']);
    return rows;
  }

  function partRows(h, scan) {
    var d = scan.device;
    var cpu = h.cpu || {};
    var sticks = h.ram.sticks;
    var type = sticks.length ? RAM_TYPES[sticks[0].type] || '' : '';
    var rows = [['Modèle', [d.manufacturer, d.model].filter(Boolean).join(' ')]];
    if (h.board) rows.push(['Carte mère', h.board]);
    rows.push(['Processeur', (cpu.name || d.cpu) + (cpu.cores ? ', ' + O.plural(cpu.cores, 'cœur') : '') + (cpu.mhz ? ', ' + (cpu.mhz / 1000).toFixed(1).replace('.', ',') + ' GHz' : '')]);
    h.gpus.forEach(function (g) {
      rows.push(['Carte graphique', g.name + (g.bytes ? ', ' + O.bytes(g.bytes) : '') + (g.driverDate ? ', pilote du ' + O.date(g.driverDate) : '')]);
    });
    rows.push(['Mémoire', whole(ramTotal(h, scan)) + (type ? ' ' + type : '') + (sticks[0] && sticks[0].speed ? ' à ' + sticks[0].speed + ' MT/s' : '') +
      (soldered(h) || !h.ram.slots ? '' : ', ' + O.plural(sticks.length, 'barrette') + ' sur ' + O.plural(h.ram.slots, 'emplacement'))]);
    h.disks.forEach(function (x) {
      rows.push([x.system ? 'Disque de Windows' : 'Autre disque', (isHdd(x) ? 'Disque dur' : x.media === 'SSD' ? 'SSD' : 'Disque') + ' ' + sold(x.bytes) + ', ' + x.name + (x.health === 'Healthy' ? ', en bonne santé' : '')]);
    });
    if (h.screen) rows.push(['Écran', h.screen.replace('x', '×') + (scan.display && scan.display.current ? ' à ' + scan.display.current + ' Hz' : '')]);
    rows.push(['Windows', scan.os.caption.replace('Microsoft ', '') + (scan.os.displayVersion ? ', version ' + scan.os.displayVersion : '')]);
    return rows;
  }

  function batteryRows(h) {
    var b = h.battery;
    if (!b) return [];
    var health = batteryHealth(h);
    var rows = [];
    if (health !== null) rows.push(['Capacité restante', health + ' % de la capacité d\'origine', health]);
    if (b.cycles) rows.push(['Cycles de charge', String(b.cycles)]);
    return rows;
  }

  function stabilityRows(h) {
    var st = h.stability;
    if (!st.readable) return [];
    var none = function (n) { return n ? String(n) : 'Aucun'; };
    return [
      ['Écrans bleus', none(st.blueScreens)],
      ['Arrêts brutaux', none(st.powerLoss)],
      ['Erreurs de disque', (st.diskErrors ? st.diskErrors + ' sur le disque de Windows' : 'Aucune sur le disque de Windows') + (st.otherDiskErrors ? ', ' + st.otherDiskErrors + ' sur un autre disque ou une clé USB' : '')],
      ['Applis qui ont planté', st.apps.length ? st.apps.map(function (a) { return a.name + ' (' + a.count + ' fois' + (a.windows ? ', partie de Windows' : '') + ')'; }).join(', ') : 'Aucune'],
    ];
  }

  var FACT_ICONS = {
    'Modèle': 'laptop', 'Carte mère': 'board', Processeur: 'pc', 'Carte graphique': 'gpu', 'Mémoire': 'memory', 'Disque de Windows': 'drive', 'Autre disque': 'drive', 'Écran': 'style', Windows: 'app',
    'Capacité restante': 'battery', 'Cycles de charge': 'update', 'Écrans bleus': 'error', 'Arrêts brutaux': 'power', 'Erreurs de disque': 'drive', 'Applis qui ont planté': 'bug',
    Type: 'wifi', 'Délai jusqu\'à la box': 'activity', 'Délai jusqu\'à Internet': 'globe', 'Adresses des sites (DNS)': 'search',
  };

  // Une ligne = nom, valeur, et une barre si un pourcentage est donné.
  function table(title, rows, note) {
    return rows.length ? (title ? '<h2>' + title + '</h2>' : '') + '<dl class="list facts">' + rows.map(function (r) {
      return '<div><dt>' + O.icon(FACT_ICONS[r[0]] || 'dot', 18) + esc(r[0]) + '</dt><dd>' + esc(r[1]) + (r[2] ? '<span class="bar' + (r[2] < 60 ? ' warn' : '') + '"><span style="width:' + r[2] + '%"></span></span>' : '') + '</dd></div>';
    }).join('') + '</dl>' + (note ? '<p class="note">' + note + '</p>' : '') : '';
  }

  O.reportSections = function (s) {
    var h = s.hardware;
    var advice = O.pcAdvice(h, s.scan);
    var out = [{ title: 'Résumé', rows: [['Note OptiPC', O.score(s).total + ' sur 100']].concat(advice.length ? advice.map(function (a) { return [a.name, a.text]; }) : [['Matériel', 'Aucun problème trouvé']]) },
      { title: 'Matériel', rows: partRows(h, s.scan).concat([['Espace libre', O.bytes(s.scan.disk.freeBytes) + ' sur ' + O.bytes(s.scan.disk.totalBytes)]]) },
      { title: 'Batterie', rows: batteryRows(h) }, { title: 'Stabilité sur 30 jours', rows: stabilityRows(h) }];
    if (s.network) out.push({ title: 'Connexion Internet', rows: [['Résultat', O.networkVerdict(s.network).name]].concat(s.network.type ? networkRows(s.network) : []) });
    return out;
  };

  // --- Jauges : un mot d'abord, le chiffre dessous --------------------------------------

  function tile(id, name, icon, word, percent, sub, tone) {
    return '<div class="tile" id="tile-' + id + '"><span class="tile-name">' + O.icon(icon, 18) + '<span>' + name + '</span></span><strong>' + word + '</strong>' +
      '<span class="bar' + (tone || '') + '"><span style="width:' + percent + '%"></span></span><small>' + sub + '</small></div>';
  }

  function tiles(s) {
    var d = s.scan.disk;
    var used = d.totalBytes ? Math.round(100 * d.usedBytes / d.totalBytes) : 0;
    var bat = s.live && s.live.battery;
    return '<div class="tiles">' + tile('cpu', 'Processeur', 'pc', '…', 0, '') + tile('ram', 'Mémoire', 'memory', '…', 0, '') +
      tile('disk', 'Disque', 'drive', used > 92 ? 'Presque plein' : used > 80 ? 'Bien rempli' : 'De la place', used, O.bytes(d.freeBytes) + ' libres', used > 92 ? ' danger' : used > 80 ? ' warn' : '') +
      (bat || s.scan.battery ? tile('battery', 'Batterie', bat && bat.plugged ? 'charging' : 'battery', '…', 0, '') : '') + '</div>';
  }

  function fill(id, percent, word, sub, tone) {
    var el = document.getElementById('tile-' + id);
    if (!el || percent === null || percent === undefined) return;
    el.querySelector('strong').textContent = word;
    el.querySelector('small').textContent = sub;
    var bar = el.querySelector('.bar');
    bar.className = 'bar' + (tone || '');
    bar.firstChild.style.width = percent + '%';
  }

  // Met à jour les jauges sans redessiner la page.
  O.showLive = function (v) {
    var bat = v.battery;
    fill('cpu', v.cpu, v.cpu >= 90 ? 'À fond' : v.cpu >= 50 ? 'Occupé' : 'Tranquille', v.cpu + ' % utilisés', v.cpu >= 90 ? ' warn' : '');
    fill('ram', v.ram, v.ram >= 90 ? 'Presque pleine' : v.ram >= 75 ? 'Un peu juste' : 'Ça va', O.bytes(v.ramTotal - v.ramUsed) + ' libres', v.ram >= 90 ? ' warn' : '');
    if (bat) fill('battery', bat.percent, bat.percent + ' %', bat.plugged ? 'Branché' : 'Sur batterie', bat.percent <= 15 ? ' danger' : '');
  };

  O.pcPage = function (s, ui) {
    var h = s.hardware;
    var advice = h ? O.pcAdvice(h, s.scan) : [];
    var disk = O.diskCheck(s.scan);
    var n = s.network;
    var v = n && O.networkVerdict(n);
    var state = !h ? s.hardwareError ? ui.verdict('warn', 'Lecture impossible', s.hardwareError, ui.button('Réessayer', 'pc-reload')) : ui.verdict('busy', 'Lecture en cours…', 'Quelques secondes la première fois.')
      : advice.length ? ui.list(advice.map(function (a) { return ui.line('todo', a.name, a.text, a.page ? ui.button('Voir', 'go', { id: a.page }) : ''); }).join(''))
        : ui.verdict('ok', 'Tout va bien', batteryHealth(h) !== null ? 'Disque, batterie et stabilité vérifiés.' : 'Disque et stabilité vérifiés.');
    return ui.header('Mon PC', 'Sa santé, et ce qu\'il y a dedans.') + state + '<h2>En ce moment</h2>' + tiles(s) +
      '<h2>Un doute ?</h2>' + ui.list(
        ui.row(ui.lead('drive'), 'Le disque', disk.last ? 'Vérifié le ' + O.date(disk.last.at) + '.' : 'Jamais vérifié. Ça prend quelques minutes.', (disk.last ? ui.value(disk.label, disk.tone) : '') + ui.button('Vérifier', 'task', { id: 'check-disk' })) +
        (s.networkBusy ? ui.line('busy', 'Test d\'Internet en cours…', 'Environ 10 secondes.') : v ? ui.line(v.tone, v.name, v.text, ui.button('Refaire', 'network-test'))
          : ui.row(ui.lead('wifi'), 'Internet', 'Lent ou coupé ? Le test trouve d\'où ça vient.', ui.button('Tester', 'network-test')))) +
      (n && n.type && !s.networkBusy ? ui.more(s, 'net', 'Détail du test', table('', networkRows(n))) : '') +
      (h ? ui.more(s, 'specs', 'Fiche technique', table('', partRows(h, s.scan)) + table('Batterie', batteryRows(h)) + table('Pannes en 30 jours', stabilityRows(h)) +
        '<p class="end">' + ui.button('Enregistrer cette fiche', 'pc-report', { disabled: s.busy }) + '</p>') : '');
  };
})(window.Opti);
