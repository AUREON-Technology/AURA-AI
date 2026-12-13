// Progressive enhancement only: the page and the setup-file download work with scripts off.
(function () {
  'use strict';

  // Copy buttons.
  document.querySelectorAll('[data-copy]').forEach(function (box) {
    var button = box.querySelector('.copy');
    var code = box.querySelector('code');
    if (!button || !code || !navigator.clipboard) {
      if (button) button.hidden = true;
      return;
    }
    button.addEventListener('click', function () {
      navigator.clipboard.writeText(code.textContent.trim()).then(function () {
        button.textContent = 'Copied';
        setTimeout(function () { button.textContent = 'Copy'; }, 1800);
      }, function () {
        button.textContent = 'Press Ctrl+C';
      });
    });
  });

  var download = document.getElementById('download');
  var downloadLabel = document.getElementById('download-label');

  // WEB-6: the download is the page's main button only when it is the right one for this visitor.
  // Off Windows it turns into a quiet outline that says who it is for (the note above it explains,
  // and the file still downloads, e.g. to carry it to a Windows PC). With no build published there
  // is nothing to download: the button says so and stops being a link.
  function quiet(label) {
    if (!download) return;
    download.classList.add('btn-secondary');
    if (downloadLabel) downloadLabel.textContent = label;
  }

  // The IDE is Windows-only: say so on anything else.
  var platform = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  if (platform && !/^win/i.test(platform)) {
    var note = document.getElementById('platform-note');
    if (note) note.hidden = false;
    quiet('Download for a Windows PC');
  }

  function noBuild() {
    quiet('No build to download yet');
    if (!download) return;
    download.removeAttribute('href');
    download.removeAttribute('download');
    download.setAttribute('aria-disabled', 'true');
  }

  // Which build is currently on offer: /desktop-ide/download/latest.json, written by the CI build
  // that deployed this site. Shown as text only (textContent), never as markup.
  var info = document.getElementById('build-info');
  if (!info || !window.fetch) return;
  fetch('/desktop-ide/download/latest.json', { cache: 'no-store' }).then(function (res) {
    // 404: nothing has been published (the downloads answer 404 too). Anything else is a hiccup.
    if (res.status === 404) throw new Error('no build');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.json();
  }).then(function (m) {
    if (!m || !m.version || !m.installer || !m.installer.sha256) throw new Error('bad manifest');
    var parts = ['Latest build ' + m.version];
    var built = m.builtAt ? new Date(m.builtAt) : null;
    if (built && !isNaN(built.getTime())) {
      parts.push('built ' + built.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }));
    }
    if (typeof m.installer.size === 'number') parts.push((m.installer.size / 1048576).toFixed(0) + ' MB');
    info.textContent = parts.join(' · ');

    var direct = document.getElementById('direct');
    if (direct) direct.hidden = false;
    var shaBox = document.getElementById('installer-sha-box');
    var sha = document.getElementById('installer-sha');
    if (shaBox && sha) {
      sha.textContent = m.installer.sha256;
      shaBox.hidden = false;
    }
  }).catch(function (err) {
    if (err && err.message === 'no build') {
      info.textContent = 'No build has been published yet — check back soon.';
      noBuild();
    } else {
      // The setup file may well be there; only the details could not be read.
      info.textContent = 'Could not check the latest build just now.';
    }
  });
})();
