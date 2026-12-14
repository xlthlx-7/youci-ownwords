// Optional end-to-end check. Requires a local Playwright installation and a web build.
// Only touches the loopback server it spawns with a disposable SQLite database.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { join, resolve } = require('node:path');
const assert = require('node:assert/strict');
const root = resolve(__dirname, '..');
const port = 18936;
const url = 'http://127.0.0.1:' + port + '/';
const output = join(root, '.cache', 'learning-check');
async function main() {
  const child = spawn(
    join(root, 'apps/api/.venv/bin/python'),
    ['scripts/preview-learning.py', '--temporary', '--port', String(port)],
    { cwd: root, stdio: ['ignore', 'ignore', 'pipe'] },
  );
  let browser;
  try {
    await new Promise((resolve, reject) => {
      let log = '';
      const timer = setTimeout(() => reject(new Error('Preview startup timed out: ' + log.slice(-500))), 20000);
      child.stderr.on('data', (buf) => {
        log = (log + buf.toString()).slice(-1200);
        // A listener already bound to this port must never be used as the test server.
        if (log.includes('Uvicorn running on ' + url.slice(0, -1))) {
          clearTimeout(timer);
          resolve();
        }
      });
      child.once('error', (err) => {
        clearTimeout(timer);
        reject(err);
      });
      child.once('exit', (code) => {
        clearTimeout(timer);
        reject(new Error('Local preview exited (' + code + '): ' + log));
      });
    });
    browser = await chromium.launch({
      executablePath: process.env.CHROME_PATH || undefined,
      headless: true,
      args: ['--disable-background-networking', '--no-first-run', '--disable-sync'],
    });
    for (const test of [homeScreens, wordStudy, sceneStudy, review]) await run(browser, test);
    console.log('Browser checks passed. Screenshots in ' + output);
  } finally {
    if (browser) await browser.close();
    if (child.pid && child.exitCode === null && !child.signalCode) {
      const exited = once(child, 'exit');
      child.kill('SIGINT');
      await exited;
    }
  }
}
async function run(browser, test) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
  });
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push(r.status() + ' ' + r.url());
  });
  await page.route('**/*', (route) =>
    route.request().url().startsWith(url) ? route.continue() : route.abort(),
  );
  const find = (name, type = 'button') =>
    page.getByRole(type, { name, exact: typeof name === 'string' }).first();
  const click = async (name, type = 'button') => find(name, type).click();
  const snap = async (name) => {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(150);
    await page.screenshot({ path: join(output, name + '.png'), fullPage: true });
    const info = await page.evaluate(() => ({ w: document.body.scrollWidth, h: document.body.scrollHeight }));
    console.log(name, info.w, info.h);
    assert(info.w <= page.viewportSize().width, 'horizontal overflow');
  };
  const fill = (label, text) =>
    page
      .getByRole(label === '具体场景' ? 'combobox' : 'textbox', { name: label, exact: true })
      .first()
      .fill(text);
  const expectText = async (text) =>
    page
      .getByText(text, { exact: typeof text === 'string' })
      .first()
      .waitFor();
  const goto = async (route) => {
    await page.goto(url + '#' + route);
    await page.waitForLoadState('networkidle');
  };
  try {
    await goto('home');
    await test({ page, find, click, snap, fill, expectText, goto, url, errors });
    assert.deepEqual(errors, []);
  } catch (error) {
    await snap('failed-' + test.name);
    console.error(errors);
    throw error;
  } finally {
    await context.close();
  }
}
async function homeScreens({ page, click, snap }) {
  for (const w of [320, 390, 1150]) {
    await page.setViewportSize({ width: w, height: 844 });
    await snap('home' + w);
  }
  await page.setViewportSize({ width: 410, height: 708 });
  assert.equal(await page.getByText('最近表达').count(), 0);
  await snap('home410');
  await click(/学习场景，当前默认/);
  await snap('picker');
  await page.getByRole('searchbox').fill('周会');
  await click('工作 / 周会');
  await snap('selected410');
  await click(/学习场景，当前工作/);
  await click(/^默认/);
  await page.setViewportSize({ width: 390, height: 844 });
  await click('场景');
  await snap('scene');
  await click('词汇');
  await click(/学习场景，当前/);
  await click('工作');
  await click('新学 6 词');
  await page.waitForSelector('.idea-field');
  await snap('word');
  await click('手动填写双语表达');
  await snap('confirm');
}
async function wordStudy({ page, find, click, snap, fill, expectText, goto, url, errors }) {
  const examples = [
    [
      'push back',
      'Could we push back the meeting by half an hour?',
      '我们能把周会推迟半小时吗？',
      '工作 / 周会',
      '推迟周会',
    ],
    [
      'follow up',
      'I will follow up with the client tomorrow.',
      '我会在明天跟进客户的情况。',
      '工作 / 协作',
      '跟进客户情况',
    ],
    [
      'bring up',
      'I want to bring up our travel plans.',
      '我想提一下我们的旅行计划。',
      '旅游 / 行程',
      '提出旅行计划',
    ],
    [
      'make time for',
      'We need to make time for this project.',
      '我们需要给这个项目腾出时间。',
      '工作 / 协作',
      '为项目腾出时间',
    ],
    [
      'figure out',
      'Can we figure out what went wrong?',
      '我们能弄清楚出什么问题了吗？',
      '工作 / 复盘',
      '查明问题',
    ],
    ['look into', 'I will look into the bug.', '我会调查这个故障。', '工作 / 复盘', '调查故障'],
  ];
  const home = async () => await (await page.request.get(url + 'api/v1/review/home')).json();
  const group = async () =>
    await (await page.request.get(url + 'api/v1/learning/groups/' + page.url().split('/').at(-1))).json();
  const start = (await home()).learning;
  assert.equal(start?.total, 5);
  const book = async () => (await home()).banks.find((s) => s.name === '职场英语');
  assert.equal((await book()).covered, 24);
  await click(/继续新学/, 'link');
  for (let index = 0; index < 9; index++) {
    await page.waitForSelector('.lesson-page');
    const g = await group();
    if (g.status !== 'active') {
      await page.waitForSelector('.learn-counts');
      await snap(g.remaining ? 'five' : 'one');
      if (!g.remaining) break;
      assert.equal(g.remaining, 1);
      await click('继续学 1 词');
      await page.waitForSelector('.idea-field');
      continue;
    }
    if (g.current.step === 'practice') {
      await page.waitForSelector('.practice-target');
      await snap('first');
      const original = (await group()).current.practice_id;
      assert.ok(original);
      await page.reload();
      await page.waitForSelector('.practice-target');
      assert.equal((await group()).current.practice_id, original);
      await click(/稍后练习，先学下一词/);
      await page.waitForSelector('.idea-field');
      continue;
    }
    const i = examples.findIndex((e) => e[0] === g.current.text);
    assert(i >= 0, 'unexpected word');
    const [word, en, zh, scene, intent] = examples[i];
    assert.equal(g.scene, '工作');
    await expectText(word);
    await page.waitForSelector('.idea-field');
    await fill('说说你的情况', intent);
    if (i === 2) {
      await click('存草稿');
      await page.waitForSelector('.study-home');
      await snap('resume');
      assert.equal((await book()).covered, 26);
      await click(/草稿/);
      await click(/bring up/);
      await page.waitForURL(/#learn\/group\//);
      await page.waitForSelector('.idea-field');
      assert.equal(await page.locator('#lesson-idea').inputValue(), intent);
      await click('工作');
      await click('旅游');
      await click('用这个场景');
      assert(await find('旅游').isVisible());
    }
    if (i === 3) assert(await find('工作').isVisible());
    await click('手动填写双语表达');
    await fill('英文', en);
    await fill('中文', zh);
    await fill('具体场景', scene);
    await fill('表达意图', intent);
    await click('预览');
    await page.locator('mark').waitFor();
    assert.equal(await page.locator('mark').innerText(), word);
    if (i === 0) {
      await snap('quote');
      await click('保存并练习');
      await page.waitForSelector('.practice-target');
    } else {
      await click(/保存并(学下一个词|查看本组结果)/);
      await page.waitForSelector('.idea-field,.learn-counts');
    }
    assert.equal((await book()).covered, 25 + i);
  }
  await expectText('本书的词都有了用法');
  await goto('home');
  await snap('complete');
  assert.equal((await book()).unseen, 0);
  await expectText('本书的词都有了用法');
  assert.equal((await book()).pending, 7);
  console.log('PASS: guided → resumed, third override, 5+1, coverage 24→30, pending 1→7');
}
async function sceneStudy({ page, find, goto, click, snap, fill, expectText, url }) {
  const home = async () => await (await page.request.get(url + 'api/v1/review/home')).json();
  const travel = async () => (await home()).banks.find((b) => b.name === '旅行口语');
  const before = await travel();
  await click('场景');
  await click('新学 记录');
  await click(/记录新表达/);
  await page.waitForSelector('.idea-field');
  await fill('具体场景', '旅游 / 行程调整');
  await fill('用自己的话说', '想推迟出发时间，把旅行推迟到周六。');
  await snap('newScene');
  await click('看看可以怎么说');
  await page.waitForSelector('.sense-list');
  await snap('hints');
  await click(/push back · 推迟/);
  await click('＋ 添加自己的说法');
  await fill('单词或短语', 'trip');
  await fill('这里的意思', '旅行');
  await click('加入这次表达');
  await click('手动填写双语表达');
  await fill('英文', 'Can we push back our trip to Saturday?');
  await fill('表达意图', '把旅行推迟到周六');
  await click('预览');
  await snap('multi');
  assert.equal(await page.locator('mark').count(), 2);
  await click('保存，稍后练习');
  await expectText('表达已保存');
  await snap('newSceneSaved');
  assert.equal((await travel()).covered, before.covered);
  assert.equal((await travel()).pending, before.pending + 1);
  const saved = (await home()).scenes.find((s) => s.name === '旅游 / 行程调整');
  assert.equal(saved.pending, 2);
  await goto('learn/scene/' + encodeURIComponent('旅游 / 行程调整'));
  await fill('用自己的话说', '我想订酒店。');
  await click('手动填写双语表达');
  await fill('英文', 'I want to book a hotel.');
  await click('仅保存表达');
  await expectText('表达已保存');
  assert.equal((await travel()).covered, before.covered);
  assert.equal((await home()).scenes.find((s) => s.id === saved.id).pending, 2);
  console.log('PASS: two senses, cross-scene reuse, expression only');
}
async function review({ page, find, click, goto, snap, expectText, url, errors }) {
  const home = async () => await (await page.request.get(url + 'api/v1/review/home')).json();
  const start = await home();
  assert.equal(start.active, null);
  const due = () => home().then((h) => h.banks.find((b) => b.name === '职场英语').due);
  async function end() {
    await click('结束本组');
    await click('确认结束本组');
    await page.waitForSelector('.study-home');
  }

  await click('词汇');
  await click(/学习场景，当前/);
  await click('工作');
  await click(/复习 [1-9] 项/);
  await page.waitForSelector('.link-prompt');
  await snap('reviewWords');
  assert.match(await page.locator('.practice-heading').innerText(), /场景回忆/);
  assert.equal(await page.locator('.practice-target').count(), 0);
  const group = (await home()).active;
  assert.ok(group.bank_id && group.scene_id);
  await click('给我提示');
  await expectText('再看一个提示');
  await snap('reviewHint');
  await page.reload();
  await page.waitForSelector('.link-prompt');
  await expectText('再看一个提示');
  await end();
  const n = await due();
  assert.equal(n, 6);
  await click('场景');
  await click(/复习 [1-9] 项/);
  await page.waitForSelector('.link-prompt');
  if (!(await page.locator('.link-prompt h2.english').count())) {
    await click('跳过');
    await click(/继续本组|下一项/);
    await page.waitForSelector('.link-prompt h2.english');
  }
  await snap('reviewScene');
  assert.match(await page.locator('.practice-heading').innerText(), /自由问答/);
  await page.evaluate(() => {
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {
      value: () => Promise.reject(new DOMException('permission denied', 'NotAllowedError')),
    });
  });
  await click('开始录音');
  await page.waitForSelector('[role=alert]');
  await snap('denied');
  assert.equal((await home()).active.processed, 0);
  await click('没想起来');
  await page.waitForSelector('.group-next');
  await snap('forgot');
  await click('下一项');
  await page.waitForSelector('.link-prompt');
  await end();
  assert.equal(await due(), n - 1);
  await click('词汇');
  await page.waitForTimeout(200);
  await snap('after');
  console.log('PASS: word recall, hint, reload, scene question, denied, forgot, shared result');
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
