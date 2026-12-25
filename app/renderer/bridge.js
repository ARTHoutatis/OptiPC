// Pont entre l'interface (window.optipc) et le backend Python (window.pywebview.api).
(function () {
  'use strict';

  var readyPromise = null;

  function apiReady() {
    return !!(window.pywebview && window.pywebview.api && typeof window.pywebview.api.scan === 'function');
  }

  function whenReady() {
    if (readyPromise) return readyPromise;
    readyPromise = new Promise(function (resolve) {
      if (apiReady()) {
        resolve();
        return;
      }
      var done = false;
      function finish() {
        if (done) return;
        done = true;
        resolve();
      }
      window.addEventListener('pywebviewready', finish, { once: true });
      // Filet de sécurité si l'événement est arrivé avant ce script.
      var tries = 0;
      var timer = window.setInterval(function () {
        tries += 1;
        if (apiReady()) {
          window.clearInterval(timer);
          finish();
        } else if (tries > 400) {
          window.clearInterval(timer);
        }
      }, 25);
    });
    return readyPromise;
  }

  function call(name) {
    var args = Array.prototype.slice.call(arguments, 1);
    return whenReady().then(function () {
      if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api[name] !== 'function') {
        throw new Error('Service indisponible.');
      }
      return window.pywebview.api[name].apply(window.pywebview.api, args);
    });
  }

  var progressHandlers = [];
  window.__optipcProgress = function (ev) {
    progressHandlers.slice().forEach(function (cb) {
      try {
        cb(ev);
      } catch (e) {
        /* ignore */
      }
    });
  };

  window.optipc = {
    scan: function () {
      return call('scan');
    },
    getCachedScan: function () {
      return call('getCachedScan');
    },
    runPlan: function (plan) {
      return call('runPlan', plan);
    },
    clearHistory: function () {
      return call('clearHistory');
    },
    restartPc: function () {
      return call('restartPc');
    },
    checkUpdates: function () {
      return call('checkUpdates');
    },
    getCachedUpdates: function () {
      return call('getCachedUpdates');
    },
    setStartupApp: function (scope, name, enabled) {
      return call('setStartupApp', scope, name, enabled);
    },
    setRefreshRate: function (hz) {
      return call('setRefreshRate', hz);
    },
    getStyle: function () {
      return call('getStyle');
    },
    setStyle: function (parts, on) {
      return call('setStyle', parts, on);
    },
    chooseWallpaper: function () {
      return call('chooseWallpaper');
    },
    getStoreApps: function () {
      return call('getStoreApps');
    },
    getHardware: function () {
      return call('getHardware');
    },
    getCachedHardware: function () {
      return call('getCachedHardware');
    },
    testNetwork: function () {
      return call('testNetwork');
    },
    getLive: function () {
      return call('getLive');
    },
    saveReport: function (sections) {
      return call('saveReport', sections);
    },
    checkCompression: function () {
      return call('checkCompression');
    },
    getMemoryUse: function () {
      return call('getMemoryUse');
    },
    closeWindow: function () {
      return call('winClose');
    },
    findBigFiles: function () {
      return call('findBigFiles');
    },
    revealFile: function (path) {
      return call('revealFile', path);
    },
    getCatalog: function () {
      return call('getCatalog');
    },
    openUrl: function (url) {
      return call('openUrl', url);
    },
    setWindowTheme: function (theme) {
      return call('setWindowTheme', theme);
    },
    getAppInfo: function () {
      return call('getAppInfo');
    },
    onProgress: function (cb) {
      progressHandlers.push(cb);
      return function () {
        var i = progressHandlers.indexOf(cb);
        if (i >= 0) progressHandlers.splice(i, 1);
      };
    },
  };

  // --- Barre de titre et redimensionnement (fenêtre sans cadre) ----------------

  function installWindowControls() {
    var existing = document.querySelector('.lite-win-controls');
    if (existing) return existing;

    var style = document.createElement('style');
    style.textContent =
      '.lite-win-controls{position:fixed;top:0;right:0;height:44px;display:flex;z-index:9999;-webkit-app-region:no-drag}' +
      ".lite-win-controls button{width:46px;height:44px;border:0;background:transparent;color:var(--text);font-family:'Segoe Fluent Icons','Segoe MDL2 Assets';font-size:10px;line-height:1;display:flex;align-items:center;justify-content:center;cursor:default;padding:0;outline:none}" +
      '.lite-win-controls button:hover{background:rgba(127,127,127,.24)}' +
      '.lite-win-controls button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}' +
      '.lite-win-controls button.close:hover{background:#c42b1c;color:#fff}';
    document.head.appendChild(style);

    var bar = document.createElement('div');
    bar.className = 'lite-win-controls';

    var btnMin = document.createElement('button');
    btnMin.type = 'button';
    btnMin.setAttribute('aria-label', 'Réduire');
    btnMin.title = 'Réduire';
    btnMin.textContent = '\uE921';

    var btnMax = document.createElement('button');
    btnMax.type = 'button';
    btnMax.setAttribute('aria-label', 'Agrandir');
    btnMax.title = 'Agrandir';
    btnMax.textContent = '\uE922';

    var btnClose = document.createElement('button');
    btnClose.type = 'button';
    btnClose.className = 'close';
    btnClose.setAttribute('aria-label', 'Fermer');
    btnClose.title = 'Fermer';
    btnClose.textContent = '\uE8BB';

    window.__optipcToggleMax = function () {
      return call('winToggleMax')
        .then(function (isMax) {
          btnMax.textContent = isMax ? '\uE923' : '\uE922';
          btnMax.setAttribute('aria-label', isMax ? 'Restaurer' : 'Agrandir');
          btnMax.title = isMax ? 'Restaurer' : 'Agrandir';
          return isMax;
        })
        .catch(function () {
          return false;
        });
    };

    btnMin.addEventListener('click', function () {
      call('winMinimize').catch(function () {});
    });
    btnMax.addEventListener('click', function () {
      window.__optipcToggleMax();
    });
    btnClose.addEventListener('click', function () {
      if (window.__optipcCanClose && !window.__optipcCanClose()) return;
      call('winClose').catch(function () {});
    });

    bar.appendChild(btnMin);
    bar.appendChild(btnMax);
    bar.appendChild(btnClose);
    document.body.appendChild(bar);
    return bar;
  }

  var titlebarBound = false;
  var lastTitleClick = 0;

  function bindTitlebar() {
    if (titlebarBound) return;
    var titlebar = document.querySelector('.titlebar');
    if (!titlebar) return;
    titlebarBound = true;
    titlebar.addEventListener('mousedown', function (ev) {
      if (ev.button !== 0) return;
      var target = ev.target;
      if (target && target.closest && target.closest('button')) return;
      var now = Date.now();
      if (now - lastTitleClick < 450) {
        lastTitleClick = 0;
        if (window.__optipcToggleMax) window.__optipcToggleMax();
        return;
      }
      lastTitleClick = now;
      call('winDragStart').catch(function () {});
    });
  }

  var currentEdge = null;
  var CURSORS = {
    left: 'ew-resize',
    right: 'ew-resize',
    top: 'ns-resize',
    bottom: 'ns-resize',
    topleft: 'nwse-resize',
    bottomright: 'nwse-resize',
    topright: 'nesw-resize',
    bottomleft: 'nesw-resize',
  };

  function edgeAt(x, y) {
    var w = window.innerWidth;
    var h = window.innerHeight;
    var b = 6;
    var l = x < b;
    var r = x > w - b;
    var t = y < b;
    var bt = y > h - b;
    if (t && l) return 'topleft';
    if (t && r) return 'topright';
    if (bt && l) return 'bottomleft';
    if (bt && r) return 'bottomright';
    if (l) return 'left';
    if (r) return 'right';
    if (t) return 'top';
    if (bt) return 'bottom';
    return null;
  }

  function installEdgeResize() {
    window.addEventListener('mousemove', function (ev) {
      if (ev.buttons !== 0) return;
      currentEdge = edgeAt(ev.clientX, ev.clientY);
      document.documentElement.style.cursor = currentEdge ? CURSORS[currentEdge] : '';
    });
    document.addEventListener('mouseleave', function () {
      currentEdge = null;
      document.documentElement.style.cursor = '';
    });
    window.addEventListener(
      'mousedown',
      function (ev) {
        if (ev.button !== 0) return;
        var edge = edgeAt(ev.clientX, ev.clientY);
        if (!edge) return;
        ev.preventDefault();
        ev.stopPropagation();
        document.documentElement.style.cursor = '';
        call('winResizeStart', edge).catch(function () {});
      },
      true,
    );
  }

  function setup() {
    installWindowControls();
    bindTitlebar();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setup);
  } else {
    setup();
  }
  installEdgeResize();
  // Filet de sécurité si la barre de titre est montée après DOMContentLoaded.
  var mo = new MutationObserver(setup);
  if (document.documentElement) {
    mo.observe(document.documentElement, { childList: true, subtree: true });
  }
})();
