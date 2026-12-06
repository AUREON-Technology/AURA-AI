#!/usr/bin/env node
// Serves a copy of aura_client/web/* and checks the shell in headless Chromium (no Flutter build):
//   - JavaScript off: the "needs JavaScript" message is visible and the splash is not covering it
//     (no endless loading bar),
//   - JavaScript on: the splash is present.
//
//   node scripts/web-shell-noscript-check.js
//
// Needs the `playwright` package and a Chromium (preinstalled in the cloud session image).
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const { chromium } = require('playwright');

const src = path.join(__dirname, '..', 'aura_client', 'web');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'aura-shell-'));
fs.cpSync(src, root, { recursive: true });
const types = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.json': 'application/json' };

const server = http.createServer((req, res) => {
  const name = new URL(req.url, 'http://x').pathname.replace(/^\/+/, '') || 'index.html';
  const file = path.join(root, name);
  if (!file.startsWith(root) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  let body = fs.readFileSync(file);
  if (name === 'index.html') body = Buffer.from(body.toString().replace('$FLUTTER_BASE_HREF', '/'));
  res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream' });
  res.end(body);
});

(async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const url = `http://127.0.0.1:${server.address().port}/`;
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const failures = [];
  try {
    for (const scheme of ['dark', 'light']) {
      // JS off
      let ctx = await browser.newContext({ javaScriptEnabled: false, colorScheme: scheme });
      let page = await ctx.newPage();
      await page.goto(url);
      const noscript = page.locator('noscript.aura-noscript');
      const text = (await noscript.textContent()) || '';
      if (!/needs JavaScript/.test(text)) failures.push(`${scheme}: noscript text missing`);
      if (!(await noscript.isVisible())) failures.push(`${scheme}: noscript message not visible`);
      if (await page.locator('#aura-splash').isVisible()) failures.push(`${scheme}: splash still shown with JavaScript off`);
      // A trial click fails when another element (the splash) would receive it at that point.
      await noscript.click({ trial: true, timeout: 2000 }).catch(() => failures.push(`${scheme}: message is covered`));
      await ctx.close();

      // JS on
      ctx = await browser.newContext({ javaScriptEnabled: true, colorScheme: scheme });
      page = await ctx.newPage();
      await page.goto(url);
      if (!(await page.locator('#aura-splash').isVisible())) failures.push(`${scheme}: splash missing with JavaScript on`);
      if (await page.locator('noscript.aura-noscript').isVisible()) failures.push(`${scheme}: noscript visible with JavaScript on`);
      await ctx.close();
    }
  } finally {
    await browser.close();
    server.close();
    fs.rmSync(root, { recursive: true, force: true });
  }
  if (failures.length) { console.error('FAIL\n' + failures.join('\n')); process.exit(1); }
  console.log('OK: JS off shows the message and no splash; JS on shows the splash.');
})();
