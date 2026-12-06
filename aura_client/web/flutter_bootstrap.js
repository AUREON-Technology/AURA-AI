{{flutter_js}}
{{flutter_build_config}}

// Start the app once the Firebase SDK is in place (firebase-sdk.js, loaded in index.html's head),
// so firebase_core_web never has to inject its own inline script. The wait is bounded: a request
// that stalls instead of failing must not keep the app from starting, so after
// FIREBASE_WAIT_MS the app starts without the SDK (sign-in then reports it is unavailable, as
// for a failed load) and a late-arriving SDK is discarded by firebase-sdk.js.
(async function () {
  var FIREBASE_WAIT_MS = 6000;
  var timer;
  try {
    if (window.__auraFirebaseReady) {
      var timeout = new Promise(function (resolve) {
        timer = window.setTimeout(function () {
          window.__auraFirebaseAbandoned = true;
          console.warn('AURA: the Firebase SDK is taking too long; starting without it.');
          resolve();
        }, FIREBASE_WAIT_MS);
      });
      await Promise.race([window.__auraFirebaseReady, timeout]);
    }
  } catch (e) {
    // firebase-sdk.js handles its own failure; start the app regardless.
  } finally {
    window.clearTimeout(timer);
  }
  _flutter.loader.load({
    serviceWorkerSettings: {
      serviceWorkerVersion: {{flutter_service_worker_version}},
    },
  });
})();
