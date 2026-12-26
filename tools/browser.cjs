const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const { spawn, spawnSync } = require('node:child_process'),
  path = require('node:path'),
  fs = require('node:fs'),
  net = require('node:net');
const assert = require('node:assert/strict');
const source = path.resolve(__dirname, '..');
const tmp = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'kit-browser-'));
const root = path.join(tmp, 'clean'),
  product = root + '/projects/资料助手',
  url = 'http://127.0.0.1:3000',
  api = 'http://127.0.0.1:8000',
  kit = 'http://127.0.0.1:18791';
const jobs = [];
const env = {
  PATH: process.env.PATH,
  HOME: process.env.HOME,
  NEXT_TELEMETRY_DISABLED: '1',
  LANG: 'en_US.UTF-8',
  TMPDIR: process.env.TMPDIR,
};
const delay = (t) => new Promise((r) => setTimeout(r, t));
const portFree = (port) =>
  new Promise((ok, fail) => {
    const s = net.createServer();
    s.once('error', fail);
    s.listen(port, '127.0.0.1', () => s.close(ok));
  });
const run = (cwd, s, setting = {}) => {
  let [p, ...args] = s.split(' ');
  const child = spawn(p, args, {
    cwd,
    env: { ...env, ...setting },
    detached: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  const log = fs.createWriteStream(path.join(tmp, 'server.log'), { flags: 'a' });
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  jobs.push(child);
  return child;
};
const stop = async (c) => {
  if (c.exitCode === null && !c.signalCode)
    try {
      process.kill(-c.pid, 'SIGTERM');
    } catch {}
  await delay(550);
};
const ready = async (u) => {
  for (let i = 0; i < 100; i++) {
    try {
      const r = await fetch(u);
      if (r.ok) return;
      if (i == 8) console.log('ready response', u, r.status);
    } catch (e) {
      if (i == 8) console.log('ready error', u, e.message, e.cause?.code);
    }
    await delay(250);
  }
  throw Error('not reachable ' + u);
};
let b;
(async () => {
  try {
    for (const port of [3000, 8000, 18791]) await portFree(port);
    fs.mkdirSync(root);
    for (const name of [
      'kit.sh',
      'forge',
      'tools',
      'docs',
      'app',
      'index.html',
      'review.html',
      'starters',
    ]) {
      fs.cpSync(path.join(source, name), path.join(root, name), {
        recursive: true,
        filter: (f) =>
          !['node_modules', '.venv', '.next', '__pycache__', 'data'].includes(path.basename(f)) &&
          (!path.basename(f).startsWith('.env') || path.basename(f) === '.env.example'),
      });
    }
    for (const args of [
      ['新建', '资料助手'],
      ['生成', '资料助手', 'all'],
    ]) {
      assert.equal(
        spawnSync('bash', ['kit.sh', ...args], { cwd: root, env, stdio: 'inherit' }).status,
        0,
      );
    }
    if (process.env.KIT_DEPENDENCIES)
      fs.cpSync(process.env.KIT_DEPENDENCIES, product + '/frontend/node_modules', {
        recursive: true,
        verbatimSymlinks: true,
      });
    else
      assert.equal(
        spawnSync('npm', ['ci', '--no-audit', '--no-fund'], {
          cwd: product + '/frontend',
          stdio: 'inherit',
        }).status,
        0,
      );
    const be = run(
      product + '/backend',
      'python3 -m uvicorn main:app --host 127.0.0.1 --port 8000',
    );
    const fe = run(product + '/frontend', 'npm run dev -- --hostname 127.0.0.1');
    run(root, 'bash kit.sh 工作台 18791');
    await delay(1200);
    await ready(api + '/health');
    await ready(url);
    await ready(kit);
    b = await chromium.launch({
      headless: true,
      executablePath: process.env.CHROME_BIN,
      args: [
        '--disable-extensions',
        '--disable-sync',
        '--no-first-run',
        '--disable-background-networking',
      ],
    });
    const errors = [];
    const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
    p.setDefaultTimeout(8500);
    p.on('pageerror', (e) => errors.push(e.message));
    p.on('dialog', async (d) => {
      if (d.message().includes('草稿')) await d.dismiss();
      else await d.accept();
    });
    const sample = async (base, suffix, label) => {
      await p.goto(base);
      await p.waitForSelector('textarea');
      await p.waitForTimeout(900);
      assert.equal(await p.locator('h1').innerText(), '资料助手');
      await p.fill('textarea', '整理本周的会议安排' + suffix);
      const [r] = await Promise.all([
        p.waitForResponse((r) => r.url().endsWith('/api/jobs')),
        p.getByRole('button', { name: '提交任务' }).click(),
      ]);
      assert.equal(r.status(), 200);
      await p
        .locator('article')
        .filter({ hasText: '整理本周的会议安排' + suffix })
        .first()
        .waitFor({ timeout: 20000 });
      console.log(
        label,
        base,
        r.status(),
        await p.locator('[role=status]').first().innerText(),
        await p.locator('article').count(),
      );
      await p.screenshot({ path: path.join(tmp, label + '.png') });
    };
    await sample(url, '01', 'default');
    await p.fill('textarea', '刷新时是否能找回我的任务');
    await Promise.all([
      p.waitForResponse((r) => r.url().endsWith('/api/jobs')),
      p.getByRole('button', { name: '提交任务' }).click(),
    ]);
    await p.waitForFunction(() => !!sessionStorage.pending);
    await p.reload();
    await p.locator('article').filter({ hasText: '刷新时是否能找回我的任务' }).first().waitFor();
    await p.setViewportSize({ width: 390, height: 840 });
    await p.screenshot({ path: path.join(tmp, 'phone.png') });
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 390);
    await p.setViewportSize({ width: 1280, height: 800 });
    await sample('http://localhost:3000', '02', 'localhost');
    await p.goto(url + '/api/history');
    await p.screenshot({ path: path.join(tmp, 'api.png') });
    await p.goto(url);
    await p.reload();
    await delay(1500);
    console.log('reload', await p.locator('article').count());
    // Replace the product boundary only in this disposable project.
    await stop(be);
    const spec = product + '/backend/product.py';
    fs.appendFileSync(
      spec,
      `
from typing import Literal
from pydantic import HttpUrl

class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: HttpUrl = Field(title="资料链接")
    count: int = Field(title="返回条数",ge=1,le=5)
    language: Literal["中文","英文"] = Field(title="输出语言")

class Plan(BaseModel):
    result: list[str]
    basis: int

DEMO={"result":["第一条","第二条"],"basis":2}
`,
    );
    run(product + '/backend', 'python3 -m uvicorn main:app --host 127.0.0.1 --port 8000');
    await p.waitForTimeout(1300);
    assert.equal((await p.request.get(api + '/health')).status(), 200);
    await p.goto(url);
    await p.getByLabel('资料链接').fill('https://example.org/guide');
    await p.getByLabel('返回条数').fill('2');
    await p.getByLabel('输出语言').selectOption('中文');
    await p.getByRole('button', { name: '提交任务' }).click();
    await p.locator('article').filter({ hasText: '第二条' }).first().waitFor();
    const rec = (await (await p.request.get(api + '/api/history')).json()).items[0];
    assert.deepEqual(JSON.parse(rec.text), {
      source: 'https://example.org/guide',
      count: 2,
      language: '中文',
    });
    assert.equal(rec.basis, 2);
    for (const input of [
      { source: 'bad', count: 2, language: '中文' },
      { source: 'https://example.org', count: 8, language: '中文' },
    ]) {
      assert.equal(
        (
          await p.request.post(api + '/api/jobs', {
            data: { request_id: '8'.repeat(32), inputs: input },
          })
        ).status(),
        422,
      );
    }
    console.log('URL / numeric limits / enum / array + integer result OK');
    await p.goto(kit);
    await p.waitForSelector('#task');
    console.log('connected', await p.locator('#projects').inputValue());
    await p.click('#task');
    await p.waitForFunction(() => document.querySelector('#toast').innerText.includes('已写入'));
    await p.click('#review');
    await p.waitForSelector('textarea[name=goal]');
    const field = (s) => 'textarea[name=' + s + ']';
    const click = (id) =>
      p
        .locator('[data-do="' + id + '"]:visible')
        .first()
        .click();
    const sync = async () => {
      const [r] = await Promise.all([
        p.waitForResponse((r) => r.url().endsWith('/action')),
        click('sync'),
      ]);
      return r.status();
    };
    await p.fill(field('problem'), '需要核实首版需求');
    await p.fill(field('goal'), '第一版');
    for (const f of await p.locator('form input:invalid,form textarea:invalid').all())
      await f.fill('试用负责人');
    await p.click('main form .primary');
    console.log('review sync', await sync());
    await p.fill(field('goal'), '');
    await p.click('main form .primary');
    await click('sync');
    await delay(300);
    assert.equal(JSON.parse(fs.readFileSync(product + '/docs/评审.json', 'utf8')).goal, '第一版');
    let doc = product + '/docs/';
    let read = () => JSON.parse(fs.readFileSync(doc + '评审.json', 'utf8'));
    assert.ok(fs.readFileSync(doc + 'PRD/工作台需求.md', 'utf8').includes('第一版'));
    await p.fill(field('goal'), '第二版');
    await p.click('main form .primary');
    await sync();
    await delay(300);
    await click('home');
    await p.waitForSelector('#task');
    const cli = (...args) =>
      spawnSync('bash', ['kit.sh', ...args], { cwd: root, env, encoding: 'utf8' });
    const newer = { ...read(), goal: '来自本地文件的新目标' };
    fs.writeFileSync(tmp + '/newer.json', JSON.stringify(newer));
    assert.equal(cli('评审', '资料助手', tmp + '/newer.json').status, 0);
    await p.click('#review');
    await p.waitForSelector(field('goal'));
    await delay(450);
    assert.equal(await p.inputValue(field('goal')), '第二版');
    await click('sync');
    await delay(300);
    assert.equal(read().goal, '来自本地文件的新目标');
    await p.goto(kit);
    await p.waitForSelector('#task');
    for (let i = 0; i < 7; i++) {
      await p.locator('#rail button').nth(i).click();
      const guide = await p.locator('#detail a').first().getAttribute('href');
      const r = await fetch(kit + '/' + guide);
      assert.equal(r.status, 200);
    }
    const large = { ...read(), name: '资料助手', demo: false };
    const row = { expected: '通过', b: { label: '通过', ms: 70, yuan: 0 } };
    large.items = Array.from({ length: 400 }, (_, i) => ({
      ...row,
      id: 'Sample' + i,
      text: '需求'.repeat(460),
    }));
    const state = await (await fetch(kit + '/state')).json();
    const token = state.token;
    let prev = state.products.find((v) => v.name === large.name).version;
    for (let n = 1; n <= 2; n++) {
      let body = JSON.stringify({ op: 'review', name: large.name, data: large, base: prev });
      const result = await fetch(kit + '/action', {
        method: 'POST',
        headers: { Origin: kit, 'Content-Type': 'application/json', 'X-Kit': token },
        body,
      });
      console.log('size test', n, Buffer.byteLength(body), result.status);
      assert.equal(result.status, 200);
      prev = (await result.json()).product.version;
    }
    const send = (base, data) =>
      fetch(kit + '/action', {
        method: 'POST',
        headers: { Origin: kit, 'Content-Type': 'application/json', 'X-Kit': token },
        body: JSON.stringify({ op: 'review', name: large.name, data, base }),
      });
    assert.equal((await send('stale', large)).status, 409);
    assert.equal((await send(prev, { ...large, goal: '' })).status, 400);
    assert.equal(read().items.length, 400);
    assert.deepEqual(errors, []);
    console.log('done');
  } finally {
    if (b) await b.close();
    for (const j of jobs) await stop(j);
    console.log('临时验收材料', tmp);
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
