/// Where a page served from [basePath] loads the database worker from.
///
/// The browser gives one shared worker to all tabs that ask for the same address, and that one
/// worker is what keeps two tabs from writing the same local database at once. The web app is
/// served at /app/ and at /web/ (docs/plans/aura-new-addresses_plan.md), so both must name the same
/// address, or a tab on each would have a worker of its own over one database.
Uri driftWorkerAddress(String basePath) =>
    Uri.parse(basePath == '/web/' ? '/app/drift_worker.js' : 'drift_worker.js');
