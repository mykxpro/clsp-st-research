// End-to-end browser regression. Launch only the dependency-free demo and temporary lab.
const { chromium } = require('playwright-core'),
  assert = require('node:assert/strict'),
  { spawn } = require('node:child_process');
const children = [];
async function app(args) {
  const child = spawn(process.env.PYTHON || '.venv/bin/python', ['-B', ...args], {
    env: { ...process.env, PYTHONPATH: process.cwd() },
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  children.push(child);
  return await new Promise((resolve, reject) => {
    child.stdout.once('data', (s) => resolve('http://127.0.0.1:' + String(s).trim().split(':').pop()));
    child.once('exit', (c) => reject(Error('server exited ' + c)));
  });
}
async function run() {
  const demo = await app(['-S', 'studio.py', '--demo', '--port', '0']),
    lab = await app(['tests/browser_lab.py']);
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: true,
    args: ['--enable-unsafe-swiftshader', '--disable-background-networking'],
  });
  try {
    const errors = [];
    const p = await browser.newPage({ viewport: { width: 1250, height: 840 } });
    p.setDefaultTimeout(15000);
    p.on('pageerror', (e) => errors.push(String(e)));
    p.on('dialog', (d) => d.accept());
    // Only the synthetic servers receive these malformed requests.
    for (const [url, code] of [
      ['/api/export/invalid', 400],
      ['/api/paper/secret', 400],
      ['/studio.py', 404],
    ]) {
      assert.equal((await p.request.get(lab + url)).status(), code);
    }
    for (const [target, body, headers, code] of [
      [demo, { action: 'text' }, {}, 400],
      [lab, { action: 'catalog' }, { Origin: 'https://example.invalid' }, 403],
      [lab, { action: 'catalog', x: 'x'.repeat(65536) }, {}, 400],
      [lab, { action: 'shell' }, {}, 400],
    ]) {
      assert.equal(
        (await p.request.post(target + '/api/studio', { data: body, headers })).status(),
        code,
      );
    }
    await p.goto(demo);
    await p.waitForSelector('canvas');
    const box = await p.locator('canvas').boundingBox();
    const before = await p.locator('canvas').screenshot();
    await p.mouse.move(box.x + 124, box.y + 215);
    await p.mouse.down();
    await p.mouse.move(box.x + 320, box.y + 215, { steps: 10 });
    await p.mouse.up();
    assert(!before.equals(await p.locator('canvas').screenshot()));
    await p.click('#expand');
    assert(await p.locator('#panel').isHidden());
    await p.keyboard.press('Escape');
    await p.click('#reset');
    await p.fill('#prompt', 'Keep this draft');
    const originalCanvas = await p.locator('canvas').elementHandle();
    await p.click('[data-mode=experiments]');
    await p.getByText('Choose an experiment').waitFor();
    assert(await originalCanvas.evaluate((el) => el === document.querySelector('canvas')));
    assert.equal(await p.locator('.study-option').count(), 2);
    await p.locator('.study-option').first().getByText('New run').click();
    await p.click('[data-act=preview]');
    await p.waitForSelector('#preview .notice');
    assert.equal(await p.locator('[data-act=start]').count(), 0);
    await p.click('[data-act=revise]');
    assert(await p.isVisible('#name'));
    await p.click('[data-mode=text]');
    await p.waitForSelector('#prompt');
    assert.equal(await p.inputValue('#prompt'), 'Keep this draft');
    await p.click('#server');
    await p.click('#refresh');
    await p.keyboard.press('Escape');
    assert.equal(await p.inputValue('#prompt'), 'Keep this draft');
    for (const path of ['how/01', 'how/02', 'guide']) {
      await p.goto(demo + '/#' + path);
      await p.waitForSelector('.math');
      assert.equal(await p.locator('canvas').count(), 0);
      if (path != 'guide')
        await p.getByText('Worked example · synthetic data', { exact: true }).waitFor();
    }
    await p.goto(lab + '/#text');
    await p.waitForSelector('canvas');
    // A listener for the right model can outlive its MLX worker.
    const down = async (route) => {
      if (route.request().postDataJSON().action !== 'catalog') return route.continue();
      const response = await route.fetch();
      const catalog = await response.json();
      for (const profile of catalog.models)
        Object.assign(profile, { online: false, error: 'Worker unavailable (HTTP 503)' });
      await route.fulfill({ json: catalog });
    };
    await p.route('**/api/studio', down);
    await p.click('#server');
    await p.click('#refresh');
    await p.getByText('MLX unavailable', { exact: true }).waitFor();
    assert.match(await p.textContent('#profile'), /HTTP 503/);
    await p.unroute('**/api/studio', down);
    await p.click('#refresh');
    await p.getByText('MLX online', { exact: true }).waitFor();
    await p.keyboard.press('Escape');
    const prompt = p.locator('#prompt');
    assert.equal(await prompt.inputValue(), '');
    assert.equal(await prompt.getAttribute('placeholder'), null);
    const sample = async () =>
      await p.evaluate(async () => {
        const el = document.querySelector('#prompt'),
          values = [];
        for (let i = 0; i < 36; i++) {
          await new Promise(requestAnimationFrame);
          const t = performance.now();
          el.value = 'Hello ' + i;
          el.dispatchEvent(new Event('input', { bubbles: true }));
          await new Promise(requestAnimationFrame);
          values.push(performance.now() - t);
        }
        return values.slice(4).sort((a, b) => a - b)[16];
      });
    const on = await sample();
    await p.click('#motion');
    assert.equal(await p.locator('canvas').count(), 0);
    const off = await sample();
    console.log('Median input-to-next-frame ms • 3D enabled', on, 'disabled', off);
    await p.selectOption('#model', { index: 2 });
    await p.selectOption('#generationreason', 'on');
    for (const text of ['hello', '[1, 2, 3]', 'Plan a day <img src=x onerror=alert(1)>']) {
      await prompt.fill(text);
      await p.click('[data-act=send]');
      await p.waitForSelector('#answer');
      assert.equal(await p.textContent('#answer'), text);
      assert.equal(await p.locator('#answer img').count(), 0);
      if (text === '[1, 2, 3]') {
        await p.click('[data-act=edit]');
        assert.equal(await prompt.inputValue(), text);
        await p.click('[data-act=reopen]');
        assert.equal(await p.textContent('#answer'), text);
      }
      if (text === 'hello') {
        await p.reload();
        await p.waitForSelector('#answer');
        assert.equal(await p.textContent('#answer'), text);
        assert(
          await p.locator('#answer').evaluate((el) => {
            const box = el.getBoundingClientRect();
            return box.top >= 0 && box.bottom <= innerHeight;
          }),
        );
        await p.selectOption('#model', { index: 2 });
        await p.selectOption('#generationreason', 'on');
      }
      await p.click('[data-act=clear]');
      await p.waitForSelector('#answer', { state: 'detached' });
    }
    for (const [id, model] of [
      ['01', 2],
      ['02', 0],
    ]) {
      if (id === '01') {
        await p.goto(lab + '/#results/01');
        await p.locator('.run').filter({ hasText: 'formal-01' }).getByText('Repeat').click();
      } else await p.goto(lab + '/#new/02');
      await p.waitForSelector('#model');
      await p.selectOption('#model', { index: model });
      await p.selectOption('#generationreason', id === '01' ? 'on' : 'high');
      if (id === '01') await p.selectOption('#repairreason', 'off');
      await p.click('[data-act=preview]');
      await p.waitForSelector('[data-act=start]');
      assert(await p.locator('#launch').evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
      const submitted = p.waitForResponse(
        (r) => r.url().endsWith('/api/studio') && r.request().postDataJSON().action === 'start',
      );
      await p.click('[data-act=start]');
      assert.equal((await submitted).status(), 200);
      console.log('Submitted', id);
      await p.reload();
      await p.goto(lab + '/#results/' + id);
      await p.waitForTimeout(500);
      await p.waitForSelector('.run', { timeout: 30000 });
      await p.waitForFunction(
        async (id) =>
          (
            await (
              await fetch('/api/studio', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: 'catalog' }),
              })
            ).json()
          ).runs.some((r) => r.config.experiment === id && r.state === 'complete'),
        id,
        { timeout: 60000 },
      );
      await p.reload();
      await p.waitForSelector('.run');
      assert.equal(await p.locator('.run').count(), id === '01' ? 2 : 1);
      await p.locator('.run').first().getByText('Open').click();
      await p.waitForSelector('.stat');
      if (id === '01') {
        await p.locator('.row').getByText('Compare', { exact: true }).first().click();
        await p.selectOption('#other', 'formal-01');
        await p.waitForSelector('table');
      }
    }
    await p.setViewportSize({ width: 390, height: 780 });
    await p.goto(lab + '/#text');
    await prompt.waitFor();
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await p.click('#motion');
    await p.waitForSelector('canvas');
    const send = await p.locator('[data-act=send]').boundingBox();
    const boxPrompt = await prompt.boundingBox();
    assert(send.y >= boxPrompt.y + boxPrompt.height && send.y + send.height <= 780);
    await p.click('.tune');
    assert(await p.isVisible('#generationreason'));
    await p.click('.tune');
    await p.fill('#prompt', 'Mobile reply');
    await p.click('[data-act=send]');
    await p.waitForSelector('#answer');
    assert.equal(await p.textContent('#answer'), 'Mobile reply');
    assert(
      await p.locator('#answer').evaluate((el) => el.getBoundingClientRect().bottom <= innerHeight + 1),
    );
    await p.click('[data-mode=experiments]');
    await p.getByText('Choose an experiment').waitFor();
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    // The manual screen normally checks MLX on load. Stub that legacy API in the browser.
    await p.route('**/api/connection', (route) =>
      route.fulfill({ json: { online: false, models: [] } }),
    );
    await p.route('**/api/state', (route) =>
      route.fulfill({
        json: {
          rows: [],
          failures: [],
          defaults: {
            model: 'synthetic',
            thinkingModels: [],
            limit: 3,
            generation: 'low',
            repair: 'high',
          },
          protocol: {
            version: 'controlled-v1',
            sizes: [[3, 5]],
            bands: ['low'],
            blocks: { pilot: 3 },
            seed: 1,
          },
        },
      }),
    );
    await p.click('[data-mode=manual]');
    await p.waitForSelector('#workspaceNav');
    await p.waitForFunction(() => document.querySelector('#connection').textContent === 'MLX offline');
    await p.getByLabel('Return to Studio').click();
    await p.waitForSelector('#answer');
    const fallback = await browser.newPage({ reducedMotion: 'reduce' });
    await fallback.addInitScript(() => (HTMLCanvasElement.prototype.getContext = () => null));
    await fallback.goto(demo);
    await fallback.getByText('Static view · WebGL unavailable').waitFor();
    await fallback.goto(demo + '/#guide');
    await fallback.waitForSelector('.math');
    assert.deepEqual(errors, []);
    console.log('Studio browser tests passed');
  } finally {
    await browser.close();
  }
}
run()
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  })
  .finally(() => children.forEach((c) => c.kill('SIGINT')));
