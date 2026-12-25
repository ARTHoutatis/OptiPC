// Traduit l'analyse brute en informations prêtes à afficher.
(function (O) {
  'use strict';

  // Icône de chaque ligne, la même partout dans l'appli.
  O.ROW_ICONS = {
    'temp-user': 'temp', thumbnails: 'image', 'reports-user': 'bug', 'webview2-cache': 'layers', 'browser-cache': 'globe', 'temp-windows': 'app', 'recycle-bin': 'clean', downloads: 'downloads',
    background: 'apps', edgebg: 'globe', widgets: 'weather', indexing: 'find', searchweb: 'search', copilot: 'bot', transparency: 'blend', visualfx: 'motion', acperf: 'zap', gamerec: 'video', notifications: 'bell-off',
    ai: 'hide', ads: 'ads', menudelay: 'menu', startup: 'power', 'trim-enable': 'zap',
    retrobar: 'taskbar', wallpaper: 'image', icons: 'folder', arrows: 'arrow', shadows: 'type', colors: 'palette', app: 'app',
  };

  // Un nettoyage système non mesurable est proposé de nouveau après ce délai.
  var RECLEAN_DAYS = 7;
  var DISK_CHECK_DAYS = 90;

  O.lastDone = function (scan, id) {
    var key = O.catalog.categoryToAdminTask[id] || id;
    return (scan.lastDone || {})[key] || null;
  };

  O.categories = function (scan) {
    return O.catalog.categories.filter(function (c) { return !c.manual; }).map(function (def) {
      var c = scan.categories.find(function (x) { return x.id === def.id; }) || { bytes: 0, accessible: false };
      var last = O.lastDone(scan, def.id);
      var unknown = def.admin && !c.accessible && c.bytes === 0;
      var dirty = c.bytes > def.residualBytes;
      var stale = !last || O.daysSince(last.at) >= RECLEAN_DAYS;
      return {
        id: def.id, def: def, bytes: c.bytes, last: last, unknown: unknown, dirty: dirty,
        recommended: (dirty || (unknown && stale)),
      };
    });
  };

  // Nettoyages en option : jamais cochés, jamais lancés sans confirmation.
  O.manual = function (scan) {
    return O.catalog.categories.filter(function (c) { return c.manual; }).map(function (def) {
      var c = scan.categories.find(function (x) { return x.id === def.id; }) || { bytes: 0, files: 0 };
      return { id: def.id, def: def, bytes: c.bytes, files: c.files, items: c.items || [], last: O.lastDone(scan, def.id) };
    });
  };

  O.reclaimable = function (scan) {
    return O.categories(scan).reduce(function (n, c) { return n + (c.dirty ? c.bytes : 0); }, 0);
  };

  O.tweaks = function (scan) {
    return O.catalog.tweaks.map(function (def) { return { id: def.id, def: def, state: (scan.tweaks || {})[def.id] || 'off' }; });
  };

  // Mémoire prise par une puce graphique intégrée. null si inconnu ou si la carte a sa propre mémoire.
  O.graphicsMemory = function (scan) {
    var d = scan.device;
    var GB = 1073741824;
    var gpu = d.gpuMemoryBytes || 0;
    var reserved = (d.ramPhysicalBytes || 0) - d.ramTotalBytes;
    if (!gpu || reserved < gpu * 0.7) return null;
    var total = Math.round(d.ramPhysicalBytes / GB);
    return { total: total, gpu: gpu, windows: d.ramTotalBytes, tooMuch: gpu > (d.ramPhysicalBytes / 6), advice: total <= 8 ? '512 Mo (ou 1 Go si vous jouez)' : '1 Go (ou 2 Go si vous jouez)' };
  };

  // Mode performance de l'alimentation : utile sur un petit processeur, inutile ou gênant si le PC est puissant ou chauffe.
  O.power = function (scan) {
    var p = scan.power;
    if (!p) return null;
    var d = scan.device;
    var strong = d.cores >= 8 || d.threads >= 12;
    var hot = p.throttled === true || p.temperature >= 85;
    var tweak = (scan.tweaks || {}).acperf === 'on';
    return {
      on: tweak || p.planHigh || p.overlayHigh, tweak: tweak, plan: p.planHigh, overlay: p.overlayHigh,
      strong: strong, hot: hot, avoid: strong || hot, temperature: p.temperature,
      reason: hot ? 'le PC chauffe' + (p.temperature ? ' (' + p.temperature + ' °C)' : '') : 'le processeur est déjà puissant',
    };
  };

  // Tout ce qui a été fait sur ce PC et qu'on déconseille, avec de quoi le corriger.
  // fix : tweak / storage / task / app = corrigé par OptiPC ; open = page de Windows ; how = à faire soi-même.
  // Les parties du style Windows XP, dans l'ordre d'affichage.
  O.STYLE = [
    { id: 'retrobar', name: 'Barre des tâches XP', desc: 'Remplace la barre de Windows 11.', admin: true, usual: 5 },
    { id: 'wallpaper', name: 'Fond d\'écran', desc: 'Ciel bleu et nuages.', own: 'Votre image.', usual: 1 },
    { id: 'icons', name: 'Icônes du bureau', desc: 'Corbeille, Ce PC, Documents et Réseau.', usual: 1 },
    { id: 'arrows', name: 'Raccourcis sans flèche', desc: 'Le bureau disparaît quelques secondes.', admin: true, usual: 12 },
    { id: 'shadows', name: 'Ombres sous les textes', desc: 'Les noms des icônes sont plus lisibles.', usual: 1 },
    { id: 'colors', name: 'Couleurs bleu et blanc', desc: 'Windows en mode clair.', usual: 1 },
    { id: 'app', name: 'OptiPC façon XP', desc: 'La fenêtre et le logo d\'OptiPC, assortis au reste.', usual: 1 },
  ];

  O.styleJob = function (parts, installed) {
    var job = O.STYLE.filter(function (p) { return parts.indexOf(p.id) >= 0; }).map(function (p) {
      return { id: 'style-' + p.id, label: p.name, admin: !!p.admin, status: 'pending', usual: p.id === 'retrobar' && !installed ? 90 : p.usual };
    });
    job.best = 0;
    return job;
  };

  O.practices = function (scan) {
    var r = scan.risks || {};
    var zip = O.compression(scan);
    var sec = O.startupApps(scan).find(function (a) { return a.protected && !a.enabled; });
    var security = O.catalog.securityUrl;
    var mem = O.graphicsMemory(scan);
    return [
      r.antivirusOff && { id: 'antivirus', name: 'Antivirus éteint', why: 'Le PC n\'est plus protégé contre les virus.', open: security },
      r.firewallOff && { id: 'firewall', name: 'Pare-feu éteint', why: 'Le PC est plus exposé, surtout sur le Wi-Fi public ou celui du lycée.', open: security },
      r.updatesOff && { id: 'updates', name: 'Mises à jour Windows bloquées', why: 'Les failles de sécurité ne sont plus corrigées.', how: 'Si le PC est géré par le lycée, c\'est peut-être voulu : demandez-leur.', open: O.catalog.windowsUpdateUrl },
      r.uacOff && { id: 'uac', name: 'Demandes d\'accord de Windows éteintes', why: 'Un programme peut modifier le PC sans vous prévenir.', how: 'Cherchez « contrôle de compte » dans le menu Démarrer, puis remontez le curseur.' },
      sec && { id: 'security-app', name: 'Alertes de Sécurité Windows éteintes', why: 'Vous pouvez manquer un message de l\'antivirus.', fix: 'app', target: sec.id },
      r.hibernateOff && { id: 'hibernate', name: 'Veille prolongée éteinte', why: 'Si la batterie se vide en veille, le travail non enregistré est perdu.', fix: 'task', target: 'hibernate-on' },
      r.pagefileOff && { id: 'pagefile', name: 'Mémoire virtuelle éteinte', why: 'Les applis peuvent planter quand la mémoire est pleine.', how: 'Cherchez « performances de Windows » dans le menu Démarrer, puis Avancé, Mémoire virtuelle, et cochez la gestion automatique.' },
      scan.trim.enabled === false && { id: 'trim', name: 'SSD mal entretenu (TRIM éteint)', why: 'Il ralentit avec le temps.', fix: 'task', target: 'trim-enable' },
      zip.drive && { id: 'drive', name: 'Disque compressé', why: zip.reason,
        fix: 'task', target: 'uncompress-drive', label: 'Décompresser' },
      mem && mem.tooMuch && { id: 'memory', name: 'Trop de mémoire réservée à la puce graphique', why: O.bytes(mem.gpu) + ' pour la puce, il reste ' + O.bytes(mem.windows) + ' à Windows sur ' + mem.total + ' Go. Conseillé : ' + mem.advice + '.',
        steps: ['Cliquez sur « Ouvrir Windows », puis sur Redémarrer maintenant à côté de Démarrage avancé.', 'Choisissez Dépannage, Options avancées, puis Paramètres du microprogramme UEFI.', 'Dans le BIOS, cherchez « UMA Frame Buffer Size », « Graphics Memory » ou « DVMT Pre-Allocated ».', 'Mettez ' + mem.advice + ', puis enregistrez avec F10.'],
        how: 'Si le PC est chiffré, retrouvez d\'abord votre clé BitLocker. Option absente ou mot de passe demandé ? Ne changez rien et quittez.', open: O.catalog.recoveryUrl },
      zip.system && { id: 'compact', name: 'Windows compressé', why: 'Ça peut ralentir le PC. À garder seulement si le disque est presque plein.', fix: 'task', target: 'compact-os-never', label: 'Décompresser' },
      scan.upgraded && scan.storageSense.enabled === true && { id: 'storage-sense', name: 'Nettoyage automatique de Windows', why: 'Vide aussi les vieux fichiers de la corbeille sans vous demander.', fix: 'storage' },
    ].filter(Boolean);
  };

  // Le disque est compressé : oui, non, ou illisible (très rare).
  O.compression = function (scan) {
    var d = scan.disk;
    var parts = { programs: 'les programmes', files: 'vos fichiers' };
    var where = (d.compressedParts || []).map(function (p) { return parts[p]; }).join(' et ');
    return {
      system: scan.compact.state === 'compact', drive: d.compressed === true, unknown: d.compressed === null,
      reason: d.compressedBox ? 'Windows compresse tout le disque : tout s\'ouvre moins vite.' : where.charAt(0).toUpperCase() + where.slice(1) + ' sont encore compressés : ils s\'ouvrent moins vite.',
      room: d.freeBytes > d.usedBytes * 0.3 + 4 * 1073741824,
    };
  };

  var APP_NAMES = { SecurityHealth: 'Sécurité Windows', RtkAudUService: 'Realtek Audio (son du PC)' };

  O.appName = function (key) { return APP_NAMES[key] || key.replace(/\.lnk$/i, ''); };

  O.startupApps = function (scan) {
    return (scan.startup.apps || []).map(function (a) {
      var id = 'app:' + a.scope + ':' + a.name;
      return {
        id: id, scope: a.scope, key: a.name, name: O.appName(a.name),
        enabled: a.enabled, protected: a.protected, last: O.lastDone(scan, id),
        admin: a.scope.indexOf('machine') === 0 || a.scope === 'commonfolder',
      };
    }).sort(function (a, b) {
      return (b.protected && !b.enabled) - (a.protected && !a.enabled) || b.enabled - a.enabled || a.name.localeCompare(b.name);
    });
  };

  O.diskCheck = function (scan) {
    var d = scan.stats.lastDiskCheck;
    if (!d) {
      var done = O.lastDone(scan, 'check-disk');
      d = done ? { at: done.at, ok: true } : null;
    }
    if (!d) return { tone: 'todo', label: 'Jamais vérifié', last: null };
    if (!d.ok) return { tone: 'warn', label: 'À revoir', last: d };
    if (O.daysSince(d.at) >= DISK_CHECK_DAYS) return { tone: 'todo', label: 'À refaire', last: d };
    return { tone: 'ok', label: 'En bon état', last: d };
  };

  // Note sur 100 : l'état du PC, moins ce qui est risqué ou en attente.
  O.score = function (s) {
    var cost = { antivirus: 35, firewall: 20, updates: 20, uac: 15 };
    var n = s.scan.score.total;
    O.practices(s.scan).forEach(function (p) { n -= cost[p.id] || 6; });
    if (s.updates && !s.updates.upToDate) n -= 5;
    n = Math.max(0, n);
    return { total: n, level: n >= 90 ? 'excellent' : n >= 75 ? 'good' : n >= 50 ? 'fair' : 'low' };
  };

  // --- Mises à jour ----------------------------------------------------------

  O.updateGroups = function (u) {
    var pending = (u && u.pending) || [];
    return {
      required: pending.filter(function (p) { return !p.optional && (!p.automatic || u.antivirusLate); }),
      optional: pending.filter(function (p) { return p.optional && !p.automatic; }),
      automatic: pending.filter(function (p) { return p.automatic; }),
      firmware: pending.filter(function (p) { return p.firmware; }),
      graphics: pending.filter(function (p) { return p.driver && !p.firmware && /display|graphi|radeon|geforce/i.test(p.title); }),
    };
  };

  O.updateStatus = function (state) {
    var u = state.updates;
    if (!u) {
      if (state.updatesBusy) return { tone: 'busy', label: 'Recherche en cours…' };
      if (state.updatesError) return { tone: 'warn', label: 'Vérification impossible', detail: state.updatesError };
      return { tone: 'todo', label: 'Pas encore vérifié' };
    }
    if (u.rebootRequired) return { tone: 'warn', label: 'Redémarrage nécessaire', detail: 'Redémarrez pour terminer les mises à jour déjà installées.' };
    if (u.upToDate) return { tone: 'ok', label: 'À jour', detail: O.updateGroups(u).automatic.length ? 'Une mise à jour de l\'antivirus est en attente, Windows l\'installe seul' : '' };
    var req = O.updateGroups(u).required;
    var drivers = req.every(function (p) { return p.driver; });
    return { tone: 'todo', label: (drivers ? O.plural(req.length, 'pilote') : O.plural(req.length, 'mise', 'mises') + ' à jour') + ' à installer' };
  };

  // Visual C++ : compare les versions installées (64 et 32 bits) à la dernière de Microsoft.
  O.visualCpp = function (s) {
    var vc = s.scan.vcredist;
    var latest = s.updates && s.updates.vcLatest;
    function parts(v) { return String(v).replace(/^v/, '').split('.').slice(0, 3).map(Number); }
    function older(v) {
      var a = parts(v);
      var b = parts(latest);
      for (var i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i] < b[i];
      return false;
    }
    if (!vc.x64 && !vc.x86) return { tone: 'todo', label: 'Non installé', action: 'Installer' };
    if (!vc.x64 || !vc.x86) return { tone: 'todo', label: 'Incomplet', action: 'Compléter' };
    if (latest) return older(vc.x64) || older(vc.x86) ? { tone: 'todo', label: 'Mise à jour disponible', action: 'Mettre à jour' } : { tone: 'ok', label: 'À jour' };
    // Sans réponse de Microsoft, une installation récente par OptiPC suffit.
    var last = O.lastDone(s.scan, 'install-vcredist');
    if (last && O.daysSince(last.at) < 30) return { tone: 'ok', label: 'À jour' };
    return { tone: 'ok', label: 'Installé' };
  };

  // « Lenovo System Driver Update (2.2) » devient « Pilote Lenovo ».
  O.updateNames = function (list) {
    var count = {};
    list.forEach(function (p) {
      var name = p.title;
      if (p.automatic) name = 'Antivirus Microsoft Defender';
      else if (p.driver) {
        var maker = p.title.split(' - ')[0].replace(/ (System|SoftwareComponent|Driver|Firmware|Extension|Update)\b.*/, '').replace(/,? (Inc\.?|ApS|Ltd\.?|Corporation|Corp\.?)$/, '');
        name = (p.firmware ? 'BIOS ' : 'Pilote ') + maker;
      }
      count[name] = (count[name] || 0) + 1;
    });
    return Object.keys(count).map(function (n) { return n + (count[n] > 1 ? ' (' + count[n] + ')' : ''); });
  };

  O.checkedText = function (state) {
    if (state.updatesBusy) return 'Recherche en cours…';
    if (!state.updates) return '';
    var at = state.updates.checkedAt;
    return 'Vérifié ' + (O.daysSince(at) === 0 ? "aujourd'hui" : 'le ' + O.date(at)) + ' à ' + O.time(at);
  };

  // --- Étapes prévues par un plan (même ordre que le backend) ------------------

  O.planSteps = function (plan) {
    var cat = O.catalog;
    var steps = [];
    var tasks = [];
    function add(id, label, admin) { steps.push({ id: id, label: label, admin: admin, status: 'pending' }); }
    function tweak(t) { return cat.tweaks.find(function (x) { return x.id === t.id; }); }
    plan.categories.forEach(function (id) {
      var task = cat.categoryToAdminTask[id];
      if (task) tasks.push(task);
      else add(id, cat.categories.find(function (c) { return c.id === id; }).name, false);
    });
    if (typeof plan.storageSense === 'boolean') add('storage-sense', 'Nettoyage automatique de Windows', false);
    plan.tweaks.forEach(function (t) { if (!tweak(t).admin) add(t.id, tweak(t).name, false); });
    tasks.concat(plan.adminTasks).forEach(function (id) { add(id, cat.adminTasks[id].name, true); });
    plan.tweaks.forEach(function (t) { if (tweak(t).admin) add(t.id, tweak(t).name, true); });
    return steps;
  };

  // Durées habituelles, en secondes : elles font avancer la barre quand Windows ne donne aucun chiffre.
  var USUAL = { 'check-disk': 120, 'install-vcredist': 90, 'compact-os-never': 150, 'clean-windows-temp': 10, 'recycle-bin': 6, 'browser-cache': 10, 'temp-user': 10 };

  O.newJob = function (plan, scan) {
    var job = O.planSteps(plan);
    job.forEach(function (x) {
      // Mesuré sur un vrai PC : environ 45 secondes par Go pour décompresser.
      x.usual = x.id === 'uncompress-drive' ? Math.max(120, (scan.disk.usedBytes / 1073741824) * 45) : USUAL[x.id] || 3;
    });
    job.best = 0;
    return job;
  };

  O.updateJob = function (job, ev) {
    var step = job.find(function (x) { return x.id === ev.id; });
    if (!step) return;
    step.status = ev.status === 'start' || ev.status === 'progress' ? 'running' : ev.status;
    if (step.status === 'running' && !step.since) step.since = Date.now();
    step.message = step.status === 'done' ? '' : ev.message || step.message;
    if (ev.freedBytes) step.freedBytes = ev.freedBytes;
    // Pour les étapes sans accord Windows, ce pourcentage est un vrai compte de fichiers.
    if (!step.admin && ev.percent >= 0) step.percent = ev.percent;
  };

  // Avancement global de 0 à 100. Chaque étape pèse selon sa durée habituelle, et la barre ne recule jamais.
  O.jobPercent = function (job) {
    var total = 0;
    var done = 0;
    job.forEach(function (x) {
      var part = 0;
      if (x.status === 'running') {
        var t = (Date.now() - x.since) / 1000;
        part = x.percent >= 0 ? x.percent / 100 : 0.97 * (1 - Math.exp((-1.8 * t) / x.usual));
      } else if (x.status !== 'pending') part = 1;
      total += x.usual;
      done += x.usual * part;
    });
    job.best = Math.max(job.best, Math.min(99, (100 * done) / total));
    return job.best;
  };

  O.jobText = function (job) {
    var now = job.find(function (x) { return x.status === 'running'; });
    var text = Math.round(O.jobPercent(job)) + ' %';
    if (!now) return job.some(function (x) { return x.admin && x.status === 'pending'; }) ? text + ', en attente de votre accord' : text;
    var t = (Date.now() - now.since) / 1000;
    var left = Math.round((now.usual - t) / 60);
    if (now.usual > 240 && left > 1) return text + ', encore ' + left + ' min environ';
    if (t > now.usual * 1.2 && t >= 20) return text + ', plus long que prévu mais toujours en cours';
    if (t >= 5) text += ', depuis ' + O.duration(now.since, Date.now());
    return text;
  };

  O.emptyPlan = function () {
    return { kind: 'custom', categories: [], adminTasks: [], tweaks: [] };
  };

  // Construit un plan depuis des clés « type:id ».
  O.planFromKeys = function (keys) {
    var plan = O.emptyPlan();
    keys.forEach(function (key) {
      var i = key.indexOf(':');
      var type = key.slice(0, i);
      var id = key.slice(i + 1);
      if (type === 'cat') plan.categories.push(id);
      else if (type === 'tweak') plan.tweaks.push({ id: id, on: true });
      else plan.adminTasks.push(id);
    });
    return plan;
  };
})(window.Opti);
