// Browser walkthrough of the TOBU interface against mock_backend.py (no ML models needed).
// Prints PASS/FAIL per check and saves screenshots to tests/ui/.fixtures/shots.
//
//   cd tests/ui && npm install          # puppeteer-core only; uses your installed Chrome
//   npm --prefix ../../client run dev   # in another terminal: the interface on :5173
//   node walkthrough.mjs                # CHROME=/path/to/chrome if not found
import puppeteer from 'puppeteer-core';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const FIX = join(HERE, '.fixtures');
const SHOTS = join(FIX, 'shots') + '/';
mkdirSync(SHOTS, { recursive: true });
const APP = process.env.APP || 'http://localhost:5173/';
const REQLOG = join(FIX, 'requests.log');
const CHROME = process.env.CHROME || ['/usr/bin/google-chrome-stable', '/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'].find((p) => existsSync(p));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  (' + detail + ')' : ''}`); };

let mock;
async function startMock(mode) {
  await stopMock();
  mock = spawn(process.env.PYTHON || 'python3', ['-I', join(HERE, 'mock_backend.py')], { env: { ...process.env, MODE: mode }, stdio: 'ignore' });
  for (let i = 0; i < 100 && !(await up()); i += 1) await sleep(200);  // first run generates the test video
  // A different backend state = a fresh app start, as when a student opens TOBU
  if (typeof page !== 'undefined' && page.url().startsWith('http')) await page.reload({ waitUntil: 'networkidle0' });
}
const up = () => fetch('http://127.0.0.1:8000/api/v1/health').then(() => true, () => false);
async function stopMock() {
  if (!mock) return;
  mock.kill();
  mock = null;
  for (let i = 0; i < 50 && await up(); i += 1) await sleep(100);  // wait until the port is free
}
const reqs = () => readFileSync(REQLOG, 'utf8');

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
const ctx = browser.defaultBrowserContext();
await ctx.overridePermissions('http://localhost:5173', ['clipboard-read', 'clipboard-write', 'clipboard-sanitized-write']);
const page = await browser.newPage();
// The first-run tour is checked in its own section (S7); elsewhere it has been seen.
// A sessionStorage key lets S7 clear it once without the next reload putting it back.
await page.evaluateOnNewDocument(() => {
  if (!sessionStorage.getItem('tour-test')) localStorage.setItem('tobu.tour', 'done');
});
await page.setViewport({ width: 1440, height: 900 });
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR ' + e.message));
const shot = (n) => page.screenshot({ path: SHOTS + n + '.png' });
const text = (sel) => page.$eval(sel, (e) => e.innerText).catch(() => null);
const count = (sel) => page.$$eval(sel, (e) => e.length);
// Select-all by keyboard: a triple-click can land as two clicks on a busy CI machine.
const clearSearch = async () => { await page.click('#search-q'); await page.keyboard.down('Control'); await page.keyboard.press('a'); await page.keyboard.up('Control'); await page.keyboard.press('Backspace'); };
const go = async (hash) => { await page.goto(APP + hash, { waitUntil: 'networkidle0' }); await sleep(300); };

try {
  writeFileSync(REQLOG, '');
  // ── S1: Search, full library ──
  await startMock('full');
  await go('#/');
  check('idle state shows example queries', (await count('.search-examples .link')) === 3);
  const examples = await page.$$eval('.search-examples .link', (ls) => ls.map((l) => l.innerText));
  check('examples come from the lecture titles', examples.includes('gradient descent'), examples.join(' | '));
  check('search box has focus on load', await page.evaluate(() => document.activeElement?.id === 'search-q'));
  check('Search button disabled when empty', await page.$eval('.search-form .btn', (b) => b.disabled));
  await shot('01-idle');

  await page.click('.search-examples .link');
  await page.waitForSelector('.hit');
  check('example query runs a search', (await count('.hit')) > 0);

  await clearSearch();
  await page.type('#search-q', 'gradient descent');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('.hits-head')?.innerText.includes('gradient descent'));
  check('5 strong results for "gradient descent"', (await count('.hit')) === 5, `${await count('.hit')} hits`);
  check('URL holds the query', page.url().includes('q=gradient+descent') || page.url().includes('q=gradient%20descent'), page.url());
  const loc = await page.$$eval('.hit-where', (els) => els.map((e) => e.innerText.trim()));
  check('locator column shows times, page, notes', loc.join('|') === '12:31|p. 7|7:00|notes|1:35', loc.join('|'));
  check('screen-only hit labelled On screen with its frame', (await text('.hits li:nth-child(3) .hit-meta')).includes('On screen') && (await count('.hits li:nth-child(3) .hit-frame')) === 1);
  check('a copy in another course is merged, not listed twice', ((await text('.hits li:nth-child(1) .hit-meta')) || '').includes('also in ML Backup'), await text('.hits li:nth-child(1) .hit-meta'));
  check('recording hit labelled Recording', (await text('.hits li:nth-child(5) .hit-meta')).includes('Recording'));
  check('query words highlighted in snippet', (await count('.hit-snippet mark')) >= 2);
  await shot('02-results');

  await page.click('.search-more');
  check('"Show 1 weaker match" reveals the 6th', (await count('.hit')) === 6);

  // keyboard
  const selIdx = () => page.$$eval('.hit', (h) => h.findIndex((x) => x.getAttribute('aria-selected') === 'true'));
  await page.focus('.hit');
  const before = await selIdx();
  await page.keyboard.press('ArrowDown');
  await sleep(200);
  const after = await selIdx();
  check('ArrowDown moves selection down one', after === before + 1, `${before} → ${after}`);
  await page.click('.hit'); // first: the lecture
  await page.waitForSelector('.preview-video');
  await page.waitForFunction(() => { const v = document.querySelector('.preview-video'); return v && v.readyState >= 1; }, { timeout: 15000 });
  await sleep(500);
  const t0 = await page.$eval('.preview-video', (v) => v.currentTime);
  check('video opens at the matched moment (751 s)', Math.abs(t0 - 751) < 2, `currentTime ${t0.toFixed(1)}`);
  check('preview title is the file', (await text('.preview-title h2')) === 'Lecture 04 - Gradient Descent.mp4');
  await page.waitForSelector('.preview-slide-now');  // slide links load after the video; let the layout settle
  await page.waitForSelector('.ts-line');
  await page.$eval('.preview-video', (v) => { v.currentTime = 10; });
  await page.$eval('.preview-time', (e) => e.scrollIntoView({ block: 'center' }));
  // A headless browser on a busy CI machine can drop the first click while the video is
  // still seeking to 10 s; click again once before judging.
  const jumped = () => page.waitForFunction(() => { const v = document.querySelector('.preview-video'); return Math.abs(v.currentTime - 751) < 3 && !v.paused; }, { timeout: 4000 }).then(() => true, () => false);
  await page.click('.preview-time');
  if (!(await jumped())) { await page.click('.preview-time'); await jumped(); }
  const t1 = await page.$eval('.preview-video', (v) => ({ t: v.currentTime, paused: v.paused }));
  check('"Play from 12:31" jumps back and plays', Math.abs(t1.t - 751) < 3 && !t1.paused, `t ${t1.t.toFixed(1)} paused ${t1.paused}`);
  await page.$eval('.preview-video', (v) => v.pause());
  await page.waitForSelector('.ts-line');
  check('transcript lists the lecture', (await count('.ts-line')) === 90, `${await count('.ts-line')} lines`);
  check('transcript chapters', (await count('.ts-chapter')) === 3);
  await sleep(400);
  const cur = await page.$eval('.ts-line[aria-current]', (e) => e.innerText).catch(() => '');
  check('transcript marks the line being said', cur.includes('12 minutes 30'), cur);
  await page.waitForSelector('.preview-slide-now');
  check('shows which slide is on screen', (await text('.preview-slide-now')).replace(/\s+/g, ' ').includes('Week 4 slides.pdf, page 7'), await text('.preview-slide-now'));
  await shot('03-preview-video');
  const lines = await page.$$('.ts-line');
  await lines[30].click();
  await sleep(500);
  const t2 = await page.$eval('.preview-video', (v) => v.currentTime);
  check('clicking a transcript line seeks there (300 s)', Math.abs(t2 - 300) < 2, `t ${t2.toFixed(1)}`);
  await page.$eval('.preview-video', (v) => v.pause());

  await page.$eval('.preview-actions .btn', (e) => e.scrollIntoView({ block: 'center' }));  // clear of the sticky player
  await page.click('.preview-actions .btn');
  await sleep(300);
  const clip = await page.evaluate(() => navigator.clipboard.readText()).catch((e) => 'ERR ' + e.message);
  check('copy quote puts passage + source on clipboard', clip.includes('gradient descent') && clip.includes('(12:31)'), clip.slice(-60));
  check('copy button confirms', (await text('.preview-actions .btn')).includes('Copied'));
  await page.evaluate(() => { window.__opened = []; window.open = (u) => { window.__opened.push(u); }; });
  const watch = await page.$$eval('.preview-actions .btn', (bs) => { const b = bs.find((x) => x.innerText.includes('Watch on YouTube')); b?.click(); return !!b; });
  const opened = await page.evaluate(() => window.__opened[0] || '');
  check('lecture from YouTube opens there at the moment', watch && opened.includes('t=751s'), opened);

  // PDF
  await page.click('.hits li:nth-child(2) .hit');
  await page.waitForSelector('.pdf canvas', { timeout: 15000 });
  await sleep(800);
  check('PDF opens on the matched page (7 of 9)', ((await text('.pdf-nav')) || '').replace(/\s+/g, ' ').includes('Page 7 of 9'), await text('.pdf-nav'));
  check('slide shows where it was discussed', ((await text('.preview-links')) || '').includes('Lecture 04'), await text('.preview-links'));
  await page.click('.pdf-nav .icon-btn:last-child');
  await sleep(500);
  check('next page goes to 8', ((await text('.pdf-nav')) || '').replace(/\s+/g, ' ').includes('Page 8 of 9'));
  check('page 8 has no lecture links', (await count('.preview-links')) === 0);
  await page.click('.pdf-nav .icon-btn:first-child');
  await page.waitForSelector('.preview-links');
  await page.click('.preview-links .link');
  await page.waitForSelector('.preview-video');
  await page.waitForFunction(() => { const v = document.querySelector('.preview-video'); return v && v.readyState >= 1 && v.currentTime > 700; }, { timeout: 15000 });
  check('a slide link opens the lecture at that moment', true);
  await page.$eval('.preview-video', (v) => v.pause());
  check('Back link names the slide page it came from', ((await text('.preview-back')) || '').replace(/\s+/g, ' ').includes('Week 4 slides.pdf, page 7'), await text('.preview-back'));
  await page.click('.preview-back');
  await page.waitForSelector('.pdf canvas', { timeout: 15000 });
  check('Back returns to the slide page', ((await text('.pdf-nav')) || '').replace(/\s+/g, ' ').includes('Page 7 of 9') && (await count('.preview-back')) === 0);
  await page.focus('.preview .icon-btn');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('.preview'));
  check('Escape closes the preview', true);
  await page.click('.hits li:nth-child(2) .hit');
  await page.waitForSelector('.pdf canvas', { timeout: 15000 });
  await shot('04-preview-pdf');

  await page.click('.preview-head .icon-btn');
  check('close button clears preview', (await count('.preview')) === 0);

  // filters
  writeFileSync(REQLOG, '');
  await page.click('.search-type:nth-child(3)'); // Slides
  await page.waitForFunction(() => document.querySelectorAll('.hit').length === 1);
  check('Slides filter sends source_types [pdf]', reqs().includes('"source_types": ["pdf"]'));
  check('Slides filter in URL', page.url().includes('type=pdf'), page.url());
  check('Slides tab marked pressed', await page.$eval('.search-type:nth-child(3)', (b) => b.getAttribute('aria-pressed') === 'true'));
  await page.click('.search-type:nth-child(2)'); // Lectures
  await page.waitForFunction(() => document.querySelectorAll('.hit').length === 3);
  check('Lectures filter includes recordings', reqs().includes('"source_types": ["video", "audio"]'));
  await page.click('.search-type:nth-child(1)');
  await page.waitForFunction(() => document.querySelectorAll('.hit').length === 5);
  await page.select('.search-course', '/home/student/BIO101');
  // BIO101's only hit is a loose one: say so, and show it on request
  await page.waitForFunction(() => document.querySelector('.empty h2')?.innerText.includes('Nothing close'));
  check('only loose matches: "Nothing close" instead of a result count', (await count('.hit')) === 0);
  await page.click('.empty .link');
  await page.waitForFunction(() => document.querySelectorAll('.hit').length === 1);
  check('loose matches labelled as loose', (await text('.hits-head')).includes('Loose matches'));
  check('course filter narrows to BIO101', (await text('.hit-title')) === 'Cell respiration.mp4');
  check('course filter in URL', page.url().includes('course='), page.url());
  await go('#/?q=gradient%20descent&type=pdf');
  await page.waitForSelector('.hit');
  check('reload restores query + filter', (await count('.hit')) === 1 && (await page.$eval('#search-q', (i) => i.value)) === 'gradient descent');

  // course timeline
  await go('#/?q=gradient%20descent');
  await page.waitForSelector('.hit');
  await page.$$eval('.search-views .search-type', (b) => b[1].click());
  await page.waitForSelector('.tl-row');
  check('"Across the course" shows one row per file', (await count('.tl-row')) === 4, `${await count('.tl-row')} rows`);
  check('timeline view in URL', page.url().includes('view=timeline'), page.url());
  await shot('05b-timeline');
  await page.click('.tl-track button');
  await page.waitForSelector('.preview');
  check('timeline mark opens the moment', ((await text('.preview-title h2')) || '').includes('Gradient Descent'));
  await page.click('.preview-head .icon-btn');
  await page.$$eval('.search-views .search-type', (b) => b[0].click());
  await page.waitForSelector('.hit');

  // slash focus
  await page.click('.topbar-mark');
  await page.mouse.click(1000, 600);
  await page.keyboard.press('/');
  check('"/" focuses the search box', await page.evaluate(() => document.activeElement?.id === 'search-q'));

  // empty + error
  await clearSearch();
  await page.type('#search-q', 'zzz');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('.empty h2')?.innerText.includes('Nothing found'));
  check('no-results state names the query', (await text('.empty h2')).includes('zzz'));
  await clearSearch();
  await page.type('#search-q', 'boom');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.notice--error');
  check('server error shows its message', (await text('.notice--error')).includes('semantic model'));
  await shot('05-error');

  // status bar
  check('top bar status shows the running job', ((await text('.status')) || '').includes('Transcribing'), await text('.status'));

  // The Search tab comes back to the last search; a filter searches the words in the box
  await go('#/?q=gradient%20descent');
  await page.waitForSelector('.hit');
  await page.click('.topbar-nav a[href="#/library"]');
  await page.waitForSelector('.library-head');
  await page.click('.topbar-nav a[href^="#/?"]');
  await page.waitForSelector('.hit');
  check('Search tab returns to the last search', (await page.$eval('#search-q', (i) => i.value)) === 'gradient descent');
  await clearSearch();
  await page.type('#search-q', 'momentum');
  await page.$$eval('.search-types .search-type', (b) => b[2].click());
  await page.waitForFunction(() => document.querySelector('.hits-head')?.innerText.includes('momentum'));
  check('a filter searches the words in the box, Enter or not', page.url().includes('q=momentum'), page.url());

  // ── S2: Library ──
  await go('#/library');
  const figs = await page.$$eval('.library-figures dd', (d) => d.map((x) => x.innerText));
  check('library figures 2 courses, 8 files, 2.8 h', figs.join(',') === '2,8,2.8', figs.join(','));
  check('a file deleted outside TOBU says so', (await page.$$eval('tbody tr', (rs) => rs.find((r) => r.innerText.includes('Old recap'))?.innerText || '')).includes('Moved or deleted'));
  check('two course tables', (await count('table.files')) === 2);
  check('failed file explains in plain words', ((await text('.files-error')) || '').includes('no sound track'), await text('.files-error'));
  const running = await page.$$eval('tbody tr', (rs) => rs.find((r) => r.innerText.includes('Backpropagation'))?.innerText || '');
  check('running file shows progress, time left, searchable so far', /45%/.test(running) && /left/.test(running) && running.includes('searchable so far'), running.replace(/\s+/g, ' '));
  check('downloaded lecture shows where it came from', (await page.$$eval('tbody tr', (rs) => rs[0].innerText)).includes('youtube.com'));
  await shot('06-library');

  writeFileSync(REQLOG, '');
  await page.click('.course:nth-of-type(1) .course-tools .icon-btn'); // scan first course
  await page.waitForSelector('.notice');
  check('scan reports up to date / found', /up to date|Found/.test(await text('.notice')), await text('.notice'));
  check('scan calls ingest/folder', reqs().includes('/ingest/folder'));

  await page.click('.library-actions .btn--primary');
  await page.waitForFunction(() => [...document.querySelectorAll('.course-title h2')].some((h) => h.innerText === 'PHYS201'));
  check('Add course folder adds PHYS201 with 2 waiting files', (await page.$$eval('.course', (cs) => cs.find((c) => c.innerText.includes('PHYS201'))?.querySelectorAll('tbody tr').length)) === 2);
  check('add-folder notice explains background indexing', (await text('.notice')).includes('Indexing runs in the background'));

  // add from a link
  await page.$$eval('.library-actions .btn', (bs) => bs.find((b) => b.innerText.includes('Add from a link')).click());
  await page.waitForSelector('.lt-input');
  await page.type('.lt-input', 'https://example.com/lecture');
  await page.click('.lt-panel .btn--primary');
  await page.waitForSelector('.lt-panel .notice--error');
  check('unsupported link explains', (await text('.lt-panel .notice--error')).includes("can't download"));
  await page.click('.lt-input'); await page.keyboard.down('Control'); await page.keyboard.press('a'); await page.keyboard.up('Control');
  await page.type('.lt-input', 'https://www.youtube.com/watch?v=xyz');
  await page.click('.lt-panel .btn--primary');
  await page.waitForFunction(() => document.querySelector('.lt-downloads')?.innerText.includes('now indexing'), { timeout: 8000 });
  check('link download finishes and indexes', true);
  await page.waitForFunction(() => [...document.querySelectorAll('tbody tr')].some((r) => r.innerText.includes('Neural Networks')), { timeout: 8000 });
  check('downloaded lecture appears in its course', true);
  await shot('06b-add-link');
  await page.click('.lt-panel .icon-btn');

  // speech quality, on its own Settings tab
  await page.click('.topbar-nav a[href="#/settings"]');
  await page.waitForSelector('.lt-choice input');
  check('Settings tab opens the settings', (await text('.settings h1')) === 'Settings');
  writeFileSync(REQLOG, '');
  await page.$$eval('.lt-choice input', (is) => is[2].click());
  await sleep(500);
  check('speech quality choice saved', reqs().includes('"transcription_quality": "best"'), reqs().split('\n').filter((l) => l.includes('settings')).join(' '));

  // search language
  writeFileSync(REQLOG, '');
  await page.click('.lt-choice input[value="multilingual"]');
  await page.waitForFunction(() => document.querySelector('[aria-labelledby="lt-speech"]')?.innerText.includes('Switching'), { timeout: 5000 }).catch(() => {});
  check('search language choice saved', reqs().includes('"search_language": "multilingual"'), reqs().split('\n').filter((l) => l.includes('settings')).join(' '));
  check('language switch says search keeps working', (await text('[aria-labelledby="lt-speech"]')).includes('Search keeps working'));
  await page.click('.lt-choice input[value="english"]');
  await sleep(300);
  await page.click('.topbar-nav a[href="#/library"]');
  await page.waitForSelector('.course');

  // remove course: confirm, cancel, confirm, remove
  const physTools = async () => (await page.$$('.course')).at(-1);
  let c = await physTools();
  await (await c.$('.course-tools .icon-btn:last-child')).click();
  check('remove asks to confirm', ((await c.evaluate((e) => e.innerText)) || '').includes('Remove from TOBU?'));
  await (await c.$('.course-confirm .btn--quiet')).click();
  check('cancel keeps the course', (await count('.course')) === 3);
  c = await physTools();
  await (await c.$('.course-tools .icon-btn:last-child')).click();
  await (await c.$('.course-confirm .btn--danger')).click();
  await page.waitForFunction(() => document.querySelectorAll('.course').length === 2);
  check('confirm removes the course', true);
  // The notice can render a moment after the course leaves the list.
  await page.waitForFunction(() => document.querySelector('.notice')?.innerText.includes('not touched'), { timeout: 5000 }).catch(() => {});
  check('removal notice says disk untouched', ((await text('.notice')) || '').includes('not touched'), await text('.notice'));

  // retry failed
  await page.$$eval('.files .link', (ls) => ls.find((l) => l.innerText === 'Retry').click());
  await page.waitForFunction(() => !document.querySelector('.files-error'));
  check('Retry turns failed into Waiting', (await page.$$eval('tbody tr', (rs) => rs.find((r) => r.innerText.includes('broken.mkv'))?.innerText)).includes('Waiting'));

  // remove a file: asks first, Cancel keeps it
  const notesRow = (sel) => page.$$eval('tbody tr', (rs, q) => rs.find((r) => r.innerText.includes('exam-notes.md')).querySelector(q).click(), sel);
  await notesRow('.files-actions .icon-btn:last-child');
  check('removing a file asks first', (await page.$$eval('tbody tr', (rs) => rs.find((r) => r.innerText.includes('exam-notes.md')).innerText)).includes('file stays on disk'));
  await notesRow('.row-confirm .btn--quiet');
  check('Cancel keeps the file', (await count('.row-confirm')) === 0);
  await notesRow('.files-actions .icon-btn:last-child');
  await notesRow('.row-confirm .btn--danger');
  await page.waitForFunction(() => ![...document.querySelectorAll('tbody tr')].some((r) => r.innerText.includes('exam-notes.md')));
  check('remove file drops the row', true);
  await shot('07-library-after-actions');

  // record: keeps going on other pages, shown in the top bar, stopped from the Library
  writeFileSync(REQLOG, '');
  await page.click('.library-actions .btn--quiet:first-child');
  await page.click('.lt-panel .btn--primary');
  await page.waitForSelector('.topbar-rec', { timeout: 8000 });
  check('recording shows in the top bar', ((await text('.topbar-rec')) || '').includes('Recording'));
  await page.click('.topbar-nav a[href^="#/"]:not([href*="library"]):not([href*="settings"])');
  await page.waitForSelector('#search-q');
  await sleep(1500);
  check('recording keeps going on the Search page', ((await text('.topbar-rec')) || '').includes('Recording'));
  await page.click('.topbar-rec');
  await page.waitForSelector('.lt-panel .btn--danger');
  check('back in the Library the recorder is still open', true);
  await page.click('.lt-panel .btn--danger');
  await page.waitForFunction(() => !document.querySelector('.topbar-rec') && document.querySelector('.lt-panel')?.innerText.includes('Recording saved'), { timeout: 8000 });
  check('stop saves the recording into the course', reqs().includes('/ingest/recording'), reqs().split('\n').filter((l) => l.includes('recording')).join(' '));
  await page.click('.lt-panel .icon-btn');

  // ── S3: empty library ──
  await startMock('empty');
  await go('#/');
  check('empty library: search points to Library', ((await text('.empty h2')) || '').includes('Add your first course'));
  await page.click('.empty .btn--primary');
  await sleep(400);
  check('"Go to Library" navigates', page.url().endsWith('#/library'));
  check('library empty state', ((await text('.empty h2')) || '').includes('No courses yet'));
  check('status says library is empty', (await text('.status')) === 'Library is empty');
  await page.click('.library-actions .btn--quiet:first-child');
  check('Record with no course says to add one first', ((await text('.notice')) || '').includes('Add a course folder first'), await text('.notice'));
  await page.click('.notice-close');
  check('a notice can be dismissed', (await count('.notice')) === 0);
  await shot('08-empty');

  // ── S4: offline ──
  await stopMock();
  await go('#/library');
  // An idle app checks the engine every 5 s
  await page.waitForFunction(() => document.querySelector('.status')?.innerText.includes('not running'), { timeout: 8000 }).catch(() => {});
  check('offline: status says engine not running', ((await text('.status')) || '').includes('Engine not running'), await text('.status'));
  check('offline: library explains', ((await text('.notice--error')) || '').includes('not running'));
  check('offline: add buttons disabled', await page.$eval('.library-actions .btn--primary', (b) => b.disabled));
  await go('#/');
  await page.type('#search-q', 'anything');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.notice--error');
  check('offline: search explains', (await text('.notice--error')).includes('not running'));
  await shot('09-offline');

  // ── S5: onboarding ──
  await startMock('fresh');
  writeFileSync(REQLOG, '');
  await go('#/');
  await page.reload({ waitUntil: 'networkidle0' });  // onboarding is checked when the app starts
  await page.waitForSelector('.onb-card');
  check('onboarding appears on first run', true);
  await shot('10-onb-1');
  await page.click('.onb-next');
  await page.waitForSelector('.onb-model');
  check('step 2 lists 4 models with sizes', (await count('.onb-models li')) === 4 && ((await text('.onb-models')) || '').includes('MB'), await text('.onb-models'));
  check('step 2 states the total download', ((await text('.onb-card')) || '').includes('1.5 GB'), (await text('.onb-card')).split('\n').find((l) => l.includes('download')));
  await shot('11-onb-2');
  await page.click('.onb-next'); // download: the mock fails once, like a dropped connection
  await page.waitForFunction(() => document.querySelector('.onb-next')?.innerText === 'Try again', { timeout: 8000 });
  check('lost connection explains and offers Try again', (await text('.onb-card .notice--error')).includes('No internet'));
  await page.click('.onb-next');
  await page.waitForFunction(() => document.querySelector('.onb-next')?.innerText === 'Continue', { timeout: 10000 });
  check('download resumes and flips to Continue', true);
  await page.click('.onb-next');
  check('Start indexing disabled until folder chosen', await page.$eval('.onb-row .btn--primary', (b) => b.disabled));
  await page.click('.onb-folder');
  await page.waitForFunction(() => document.querySelector('.onb-folder')?.innerText.includes('PHYS201'));
  await shot('12-onb-3');
  await page.click('.onb-row .btn--primary');
  await page.waitForFunction(() => !document.querySelector('.onb-card'));
  check('finishing onboarding indexes the folder', reqs().includes('/ingest/folder') && reqs().includes('PHYS201'));
  check('finishing onboarding marks it complete', reqs().includes('onboarding-completed'));

  // ── S5b: onboarding with the sample course ──
  await startMock('fresh');
  await go('#/');
  await page.reload({ waitUntil: 'networkidle0' });
  await page.waitForSelector('.onb-card');
  await page.click('.onb-next');
  await page.waitForSelector('.onb-model');
  await page.click('.onb-next');
  await page.waitForFunction(() => document.querySelector('.onb-next')?.innerText === 'Try again', { timeout: 8000 });
  await page.click('.onb-next');
  await page.waitForFunction(() => document.querySelector('.onb-next')?.innerText === 'Continue', { timeout: 10000 });
  await page.click('.onb-next');
  await page.$$eval('.onb-row .btn', (bs) => bs.find((b) => b.innerText.includes('sample')).click());
  await page.waitForFunction(() => !document.querySelector('.onb-card'), { timeout: 10000 });
  await go('#/library');
  const sampleShown = await page.waitForFunction(() => [...document.querySelectorAll('.course-title h2')].some((h) => h.innerText.includes('sample')), { timeout: 8000 }).then(() => true, () => false);
  check('sample course lands in the library', sampleShown);
  await shot('12b-sample-course');

  // ── S6: phone ──
  await startMock('full');
  await page.setViewport({ width: 375, height: 812 });
  await go('#/?q=gradient%20descent');
  await page.waitForSelector('.hit');
  const sw = await page.evaluate(() => document.documentElement.scrollWidth);
  check('phone: no horizontal scroll', sw <= 375, `scrollWidth ${sw}`);
  await shot('13-phone-results');
  await page.click('.hit');
  await page.waitForSelector('.preview');
  const sheetVisible = await page.$eval('.search-sheet', (e) => getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width > 300);
  check('phone: preview opens full screen', sheetVisible);
  await shot('14-phone-preview');
  await page.click('.preview-head .icon-btn');
  check('phone: close returns to results', await page.$eval('.search-sheet', (e) => getComputedStyle(e).display === 'none'));

  // ── S7: first-run tour and appearance ──
  await page.setViewport({ width: 1440, height: 900 });
  await page.evaluate(() => { sessionStorage.setItem('tour-test', '1'); localStorage.removeItem('tobu.tour'); });
  await go('#/');
  await page.waitForSelector('.tour-card', { timeout: 8000 });
  check('tour starts on first run once files are ready', ((await text('#tour-title')) || '').includes('Ask in your own words'));
  const spotOnSearch = await page.waitForFunction(() => {
    const spot = document.querySelector('.tour-spot')?.getBoundingClientRect();
    const box = document.querySelector('#search-q')?.getBoundingClientRect();
    return spot && box && spot.width > box.width && Math.abs(spot.left - box.left) < 12;
  }, { timeout: 5000 }).then(() => true, () => false);
  check('tour points at the search box', spotOnSearch);
  check('one panda on screen during the tour', await page.$$eval('.mascot', (ms) => ms.filter((m) => getComputedStyle(m).visibility !== 'hidden' && m.getBoundingClientRect().width > 0).length) === 1);
  for (let n = 0; n < 3; n += 1) { await page.click('.tour-foot .btn--primary'); await sleep(250); }
  await page.waitForFunction(() => location.hash.startsWith('#/library'));
  check('tour step 4 opens the Library', ((await text('#tour-title')) || '').includes('Your courses'));
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('.tour'));
  check('Escape ends the tour and remembers it', await page.evaluate(() => localStorage.getItem('tobu.tour') === 'done'));
  await go('#/settings');
  await page.waitForSelector('.settings-help .btn');
  await page.click('.settings-help .btn');
  await page.waitForSelector('.tour-card');
  check('Settings can show the tour again', true);
  await page.click('.tour-foot .btn--quiet');
  await page.waitForFunction(() => !document.querySelector('.tour'));
  await go('#/settings');
  await page.click('.seg-option input[value="dark"]');
  check('Dark theme applies at once', await page.evaluate(() => document.documentElement.dataset.theme === 'dark'));
  await page.click('.seg-option input[value="bamboo"]');
  await page.click('.seg-option input[value="l"]');
  check('accent and text size apply', await page.evaluate(() => document.documentElement.dataset.accent === 'bamboo' && getComputedStyle(document.documentElement).fontSize === '17px'));
  await page.reload({ waitUntil: 'networkidle0' });
  check('appearance is kept after a restart', await page.evaluate(() => document.documentElement.dataset.theme === 'dark' && document.documentElement.dataset.accent === 'bamboo'));
  await shot('15-settings-dark');
  await page.evaluate(() => localStorage.removeItem('tobu.appearance'));
} catch (e) {
  check('script error', false, e.message.split('\n')[0]);
  await shot('zz-crash').catch(() => {});
} finally {
  const relevant = consoleErrors.filter((e) => !/ERR_CONNECTION_REFUSED|Failed to load resource|Network Error/.test(e));
  check('no unexpected console errors', relevant.length === 0, relevant.slice(0, 3).join(' | '));
  await browser.close();
  await stopMock();
  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - failed}/${results.length} passed`);
  process.exitCode = failed ? 1 : 0;
}
