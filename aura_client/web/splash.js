// Removes the loading splash once Flutter has painted. Flutter dispatches `flutter-first-frame`
// on the window. If it has not by the fallback, the boot failed or is stuck: the splash stays and
// says so, with a reload link, instead of vanishing onto an empty page. Plain English on purpose
// (the app's own localisation is not loaded when this is needed), built with textContent, and
// external to the page because the host's Content-Security-Policy forbids inline script.
(function () {
  var FALLBACK_MS = 30000;
  function remove() {
    var el = document.getElementById('aura-splash');
    if (el && el.parentNode) el.parentNode.removeChild(el);
  }
  function showFailure() {
    var el = document.getElementById('aura-splash');
    if (!el || el.getAttribute('data-failed')) return;
    el.setAttribute('data-failed', 'true');
    el.setAttribute('role', 'alert');
    var bar = el.querySelector('.aura-splash-bar');
    if (bar && bar.parentNode) bar.parentNode.removeChild(bar);
    var msg = document.createElement('div');
    msg.className = 'aura-splash-error';
    msg.textContent = 'AURA could not start. Check your connection and reload.';
    var link = document.createElement('a');
    link.className = 'aura-splash-reload';
    link.href = window.location.href;
    link.textContent = 'Reload';
    el.appendChild(msg);
    el.appendChild(link);
  }
  // Kept after the fallback too: a slow start that does paint still clears the message.
  window.addEventListener('flutter-first-frame', remove);
  window.setTimeout(showFailure, FALLBACK_MS);
})();
