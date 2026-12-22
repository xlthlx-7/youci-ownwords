// Optional end-to-end check. Requires a local Playwright installation and a web build.
// Only touches the loopback server it spawns with a disposable SQLite database.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { join, resolve } = require('node:path');
const assert = require('node:assert/strict');
const root = resolve(__dirname, '..');
const stories = process.argv.includes('--stories');
const situations = stories || process.argv.includes('--situations');
const port = stories ? 18938 : situations ? 18937 : 18936;
const url = 'http://127.0.0.1:' + port + '/';
const output = join(root, '.cache', 'learning-check');
async function main() {
  const child = spawn(
    join(root, 'apps/api/.venv/bin/python'),
    ['scripts/preview-learning.py', '--temporary', '--port', String(port), ...(situations ? ['--situations'] : [])],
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
    const tests = stories ? [shortStories] : situations ? [situationFlows] : [homeScreens, wordStudy, sceneStudy, review, sceneLibrary, manageScenes];
    for (const test of tests) await run(browser, test);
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
async function shortStories({page, click, snap, goto, fill, expectText, url}) {
  await page.setViewportSize({width:375,height:812});
  await goto('settings');
  await click('4 句');
  await click('3 · 进阶');
  await click('保存生成偏好');
  await expectText(/已设置为最多 4 句/);
  await page.reload();
  await expectText(/已设置为最多 4 句/);
  await snap('story-pref');
  await goto('home');
  await click('新学 6 词');
  const idea='客户要来，能把会议推迟到周五吗？大家方便吗？';
  await fill('说说你的情况',idea);
  await click('整理成英文表达');
  await expectText('请求推迟会议');
  const box=name=>page.getByRole('checkbox',{name});
  assert(await box(/目标词/).isDisabled());
  assert(await box(/目标词/).isChecked());
  assert.equal(await box(/work for/).isChecked(),false);
  await box(/work for/).check();
  await page.reload();
  await expectText(/加入复习 · 已选 2 项/);
  assert(await box(/work for/).isChecked());
  await snap('story-word');
  await click('保存并练习');
  await page.locator('.practice-target').filter({hasText:'push back'}).waitFor();
  const group=await (await page.request.get(url+'api/v1/learning/groups/'+page.url().split('/').at(-1))).json();
  assert.equal(group.confirmed,1);
  assert.equal(group.total,5);
  await goto('library/scenes');
  await click('工作','link');
  await click(/会议沟通/,'link');
  await click(/整合练习 · 请求推迟会议/,'link');
  await fill('英文回答','Could we push back the meeting until Friday?');
  await snap('story-round');
  await click('核对我的表达');
  await expectText(/这次用到的语块 · 1 \/ 2/);
  await expectText('这次未用，不扣分');
  await snap('story-feedback');
  await click('对照原文','link');
  await click('查看完整表达');
  await click(/come over.*加入复习/);
  await expectText('已加入待首练');
  await snap('story-add');
  await goto('learn/scene/'+encodeURIComponent('工作 / 会议沟通'));
  await fill('用自己的话说',idea);
  await click('生成短段落');
  await expectText(/加入复习 · 已选 1 项/);
  assert(await box(/push back/).isChecked());
  await box(/push back/).uncheck();
  await expectText(/加入复习 · 已选 0 项/);
  await box(/come over/).check();
  await click('保存，稍后练习');
  await expectText('表达已保存');
  console.log('PASS: story preferences, 3 sentences, locked word, independent review, integrated response, add later, scene defaults');
}

async function situationFlows({page, click, snap, goto, fill, expectText, url}) {
  const path = '工作 / 会议沟通';
  const calls = [];
  const saved = [];
  page.on('request', (req) => {
    if (req.url().startsWith(url + 'api/v1/ai/')) calls.push(req.url().split('/').pop());
  });
  page.on('response', async (res) => {
    if (res.url().startsWith(url + 'api/v1/expressions') && ['POST', 'PUT'].includes(res.request().method()))
      saved.push(await res.json());
  });
  await page.setViewportSize({width: 375, height: 812});
  await goto('learn/word/push%20back/' + encodeURIComponent('推迟'));
  await fill('说说你的情况', '可以把今天的周会推迟半小时吗？');
  await click('整理成英文表达');
  await expectText('建议新建');
  await expectText('请求推迟会议');
  await snap('situation-create');
  await click('保存，稍后练习');
  await expectText('表达已保存');
  await goto('learn/scene/' + encodeURIComponent(path));
  await fill('用自己的话说', '客户电话还没结束，能把会议推迟一小时吗？');
  await click('看看可以怎么说');
  await click(/push back · 推迟/);
  await click('用选中的说法整理表达');
  await expectText('沿用已有');
  await snap('situation-reuse');
  await click('调整归类');
  await page.getByRole('dialog').getByText('请求推迟会议', {exact:true}).waitFor();
  await snap('situation-picker');
  await page.getByRole('dialog').getByRole('button',{name:'取消'}).click();
  await click('保存，稍后练习');
  await expectText('已添加例句，原复习进度保留。');
  await goto('new/custom');
  await fill('你的原始材料', '我们能推迟会议吗？');
  await click('整理并补齐材料');
  await expectText('沿用已有');
  await click(/＋ push back/);
  await page.getByLabel('这个语块的意思').pressSequentially('推迟');
  await snap('situation-paste');
  await click('确认用法并保存');
  await page.waitForURL(/#expression\//);
  const id = page.url().split('/').pop();
  await goto('edit/' + id);
  await expectText('沿用已有');
  await click('AI 重新归纳');
  await expectText('想做的事相同，时间和原因留在个人表达里。');
  await fill('中文对照', '已决定推迟会议，请大家留意。');
  await fill('英文表达', 'We have decided to push back our meeting.');
  await fill('中文对照', '已决定推迟会议，请大家留意时间。');
  await click('AI 归纳情景');
  await expectText('通知会议延期');
  await snap('situation-edit');
  await click('确认用法并保存');
  await page.waitForURL(/#expression\//);
  await goto('edit/' + id);
  await expectText('通知会议延期');
  assert.equal(saved.length, 4);
  const links = saved.map(item => item.confirmed_links[0]);
  assert.equal(new Set(links.slice(0,3).map(item => item.link_id)).size, 1);
  assert.notEqual(links[0].link_id, links[3].link_id);
  assert.equal(saved[3].confirmed_links.length, 1);
  assert.deepEqual(calls, ['generate','generate','complete','classify','classify']);
  console.log('PASS: automatic assignment, shared use, paste and targeted reclassification');
}

async function homeScreens({ page, click, snap, goto }) {
  await page.setViewportSize({ width:377, height:708 });
  await goto('library/scenes');
  const folders=page.locator('.nb-grid a');
  await folders.first().waitFor();
  assert.equal(await folders.count(),2);
  assert(Math.abs((await folders.first().boundingBox()).width-(await folders.last().boundingBox()).width)<1);
  await snap('folders-two-377');
  await click('目录');
  await click('展开工作');
  await page.locator('.nb-child').first().waitFor();
  await snap('folders-tree-377');
  await click('网格');
  await goto('home');
  await page.locator('.study-home').waitFor();
  const headline = page.locator('.study-banner h1');
  assert.equal(await headline.textContent(), '让每个词，都有你的故事。');
  assert.equal(await page.locator('.home-screen, .home-greeting, .sidebar .slogan').count(), 0);
  for (const w of [320, 375, 390, 1150]) {
    await page.setViewportSize({ width: w, height: 844 });
    const lines = await headline.evaluate((el) => el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight));
    assert(Math.abs(lines - 2) < 0.05, 'Expected a two-line slogan at width ' + w);
    await snap('home' + w);
  }
  await page.setViewportSize({ width: 410, height: 708 });
  assert.equal(await page.getByText('最近表达').count(), 0);
  await snap('home410');
  await click(/学习场景，当前智能匹配/);
  await snap('picker');
  for (const name of ['工作', '日常', '社交', '旅行', '学习', '兴趣', '健康', '公共事务']) {
    assert.equal(await page.getByRole('button', { name, exact: true }).count(), 1);
  }
  const search = page.getByRole('searchbox');
  await click('自定义场景');
  await search.fill('亲子／睡前聊天');
  await page.getByRole('button', {name: /使用「亲子 \/ 睡前聊天」/}).waitFor();
  await search.fill('旅游');
  await page.getByRole('button', {name: '旅行', exact: true}).waitFor();
  await page.getByRole('searchbox').fill('周会');
  await click('工作 / 周会');
  await snap('selected410');
  await click(/学习场景，当前工作/);
  await click(/^智能匹配/);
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
async function classify(page, scene, label) {
  await page.getByRole('button', {name: '选择归类', exact: true}).click();
  const sheet = page.getByRole('dialog');
  await sheet.getByLabel('具体场景').fill(scene);
  await sheet.getByRole('textbox', {name: /新建情景/}).fill(label);
  await sheet.getByRole('button', {name: '确认归类'}).click();
  await sheet.waitFor({state: 'hidden'});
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
      '旅行 / 行程',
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
      await click('旅行');
      await click('用这个场景');
      assert(await find('旅行').isVisible());
    }
    if (i === 3) assert(await find('工作').isVisible());
    await click('手动填写双语表达');
    await fill('英文', en);
    await fill('中文', zh);
    await classify(page, scene, intent);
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
  await fill('具体场景', '旅行 / 行程调整');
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
  await classify(page, '旅行 / 行程调整', '请求推迟行程');
  await click('预览');
  await snap('multi');
  assert.equal(await page.locator('mark').count(), 2);
  await click('保存，稍后练习');
  await expectText('表达已保存');
  await snap('newSceneSaved');
  assert.equal((await travel()).covered, before.covered);
  assert.equal((await travel()).pending, before.pending + 1);
  const saved = (await home()).scenes.find((s) => s.name === '旅行 / 行程调整');
  assert.equal(saved.pending, 2);
  await goto('learn/scene/' + encodeURIComponent('旅行 / 行程调整'));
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

async function sceneLibrary({page, find, click, snap, goto, url, expectText}) {
  await goto('library/scenes');
  await page.locator('.nb-grid a').first().waitFor();
  for (const w of [375, 390, 410, 1150]) {
    await page.setViewportSize({width:w, height:844});
    await snap('library' + w);
  }
  await page.setViewportSize({width:390, height:844});
  assert.equal(await page.getByText('亲子').count(), 0);
  await click('旅行', 'link');
  await page.locator('.il-row').filter({hasText:'行程调整'}).click();
  await page.locator('.nb-file').filter({hasText:'请求推迟行程'}).waitFor();
  await snap('library-scene');
  await click(/仅保存的表达/, 'link');
  await page.locator('.il-row').first().waitFor();
  await page.goBack();
  await find('显示语块').waitFor();
  assert.equal(await page.locator('.il-chunks').count(),0);
  await click('显示语块');
  await page.locator('.il-chunks').first().waitFor();
  await click('隐藏语块');
  await page.locator('.nb-file').filter({hasText:'请求推迟行程'}).click();
  await find('练这个情景').waitFor();
  assert.equal(await page.locator('mark').count(),2);
  await snap('library-intent');
  await click('置顶情景');
  await find('取消置顶').waitFor();
  await page.reload();
  await find('取消置顶').waitFor();
  await click('情景选项');
  await click('重命名情景');
  await page.getByLabel('情景名称',{exact:true}).fill('商量推迟行程');
  await click('保存名称');
  await page.getByRole('heading',{name:'商量推迟行程'}).waitFor();
  await goto('library/scenes');
  await click(/商量推迟行程/,'link');
  await find('取消置顶').waitFor();
  const [,sid,iid]=page.url().match(/#library\/intent\/([^/]+)\/([^/]+)/);
  await click('添加表达','link');
  await expectText(/已选情景 · 商量推迟行程/);
  await snap('library-prefill');
  await click('关闭');
  await goto('library/scenes');
  await page.getByRole('searchbox').fill('push back');
  await page.locator('.il-row').filter({hasText:'语块'}).filter({hasText:'商量推迟行程'}).click();
  await find('练这个情景').waitFor();
  await page.goBack();
  await page.getByRole('searchbox').waitFor();
  assert.equal(await page.getByRole('searchbox').inputValue(), 'push back');
  assert(!JSON.stringify(await page.evaluate(()=>[location.href,history.state])).includes('push back'));
  await snap('library-search');
  assert.equal(await page.locator('.il-bar a[href="#library/manage"]').count(),0);
  await goto('settings');
  await click(/^内容管理/, 'link');
  await find('批量选择').waitFor();
  await click('管理标签','link');
  await find('新增标签').waitFor();
  await goto('library/intent/' + sid + '/' + iid);
  await click('练这个情景');
  await expectText('试着说一遍');
  await snap('library-round');
  const active=async()=> (await (await page.request.get(url+'api/v1/review/home')).json()).active;
  const group=await active();
  assert.equal(group.scene_id,sid);
  assert.equal(group.intent_id,iid);
  // Both uses were confirmed against the same sentence. One per group.
  assert.equal(group.total,1);
  const snapshot=await (await page.request.get(url+'api/v1/review/groups/'+group.id)).json();
  assert.equal(snapshot.remaining,1);
  await page.reload();
  await expectText('试着说一遍');
  assert.equal((await active()).id,group.id);
  await goto('library/intent/' + sid + '/' + iid);
  await click('继续本组','link');
  await expectText('试着说一遍');
  assert.equal((await active()).intent_id,iid);
  await goto('library/intent/' + sid + '/' + iid);
  await click('添加表达','link');
  const editor=page.getByRole('dialog',{name:'添加表达'});
  const idea=editor.getByLabel('我想说',{exact:true});
  await idea.fill('明天下雨，能把行程推迟一天吗？');
  await click('关闭');
  await click('添加表达','link');
  assert.equal(await idea.inputValue(),'明天下雨，能把行程推迟一天吗？');
  await click('看看可以怎么说');
  await click(/push back · 推迟/);
  await click('手动填写双语表达');
  await page.getByLabel('英文',{exact:true}).fill('Could we push back our trip by one day?');
  await snap('library-capture');
  await click('保存，稍后练习');
  await page.getByRole('dialog').waitFor({state:'detached'});
  await expectText(/2 条个人表达/);
  await click('情景选项');
  await click('移动到…');
  await page.getByLabel('搜索目标文件夹').fill('协作');
  await click(/工作 \/ 协作/);
  await page.waitForURL(u=>u.hash.endsWith('/'+iid)&&!u.hash.includes('/'+sid+'/'));
  await page.reload();
  await find('取消置顶').waitFor();
  await expectText(/2 条个人表达/);
  await expectText('协作');
  const moved=await active();
  assert.equal(moved.id,group.id);
  assert.equal(moved.scene_id,page.url().split('/').at(-2));
  assert.equal(moved.intent_id,iid);
  console.log('PASS: scene library, saved-only, prefill, private search, guided intent group and resume');
}

async function manageScenes({page, find, click, snap, goto, expectText, url}) {
  await page.setViewportSize({width:377,height:708});
  await goto('library/scenes');
  const dialog=page.getByRole('dialog');
  await click('新建场景');
  await page.getByLabel('分类名称', {exact:true}).fill('家庭生活');
  await click('保存分类');
  await expectText('已新增分类');
  await dialog.getByRole('button',{name:'管理场景'}).click();
  await find('编辑 家庭生活').waitFor();
  await snap('scene-manager');
  await click('关闭');
  await find('家庭生活','link').waitFor();
  // Only this disposable fixture gets extra scenes for the horizontal-overflow check.
  const testScenes=['学习','社交','兴趣','公共事务','健康','采访与社区生活','我的自定义分类示例名称很长','家庭生活 / 睡前聊天'];
  let eid;
  for(const [i,scene] of testScenes.entries()){
    const response=await page.request.post(url+'api/v1/expressions',{data:{
      source:'scene',title:'练习表达'+i,scenes:[scene],words:[],client_request_id:crypto.randomUUID(),
      sentences:[{en:'I like reading before bed.',zh:'睡前我喜欢看书。'}],
    }});
    assert.equal(response.status(),201);
    eid=(await response.json()).id;
  }
  await page.reload();
  await find('家庭生活','link').waitFor({state:'attached'});
  const grid=page.locator('.nb-grid');
  assert(await grid.locator('a').count()>=10);
  for (const width of [377,320]){
    await page.setViewportSize({width,height:708});
    assert(await grid.evaluate(el=>el.scrollWidth<=el.clientWidth));
    await snap('scene-folders-'+width);
  }
  await page.setViewportSize({width:377,height:708});
  await click('目录');
  await click('展开家庭生活');
  await page.locator('.nb-child').filter({hasText:'睡前聊天'}).waitFor();
  await snap('scene-tree-377');
  await click('网格');
  await click('家庭生活','link');
  await page.locator('.nb-heading h1').filter({hasText:'家庭生活'}).waitFor();
  await click(/睡前聊天/,'link');
  await find('编辑场景').waitFor();
  const legacyId=page.url().split('/').at(-1);
  await goto('library/scenes/'+legacyId);
  assert.equal(await page.getByRole('button',{name:'管理场景与标签'}).count(),0);
  await click('编辑场景');
  await page.getByLabel('场景名称',{exact:true}).fill('一起读书');
  await click('保存修改');
  await page.locator('.nb-heading h1').filter({hasText:'一起读书'}).waitFor();
  await click('编辑场景');
  await snap('scene-editor');
  await click('删除场景');
  await expectText(/保留全部 1 份表达/);
  await snap('scene-remove');
  await click('取消');
  await click('删除场景');
  await click('确认删除');
  await find('新建场景').waitFor();
  await page.getByRole('link',{name:/未归类的表达/}).click();
  await page.getByRole('link',{name:'练习表达7'}).waitFor();
  assert.equal((await (await page.request.get(url+'api/v1/expressions/'+eid)).json()).scenes.length,0);
  await click('批量整理','link');
  await click('批量选择');
  await page.getByRole('checkbox',{name:/练习表达7/}).check();
  await click('调整场景');
  await expectText('批量调整场景');
  await snap('content-bulk');
  await dialog.getByRole('button',{name:'取消'}).click();
  await goto('library/manage');
  await find('批量选择').waitFor();
  await snap('content-settings');
  await page.screenshot({path:join(output,'content-377.png')});
  assert(page.url().endsWith('#settings/content'));
  await click('管理标签','link');
  await click('新增标签');
  await page.getByLabel('新标签名称').fill('常用反馈');
  await click('保存标签');
  await click('常用反馈');
  await expectText('还没有相关表达');
  assert.equal(await page.getByRole('combobox',{name:'筛选标签'}).locator('option:checked').innerText(),'常用反馈');
  console.log('PASS: folder grid and tree, custom paths, rename, safe removal, unclassified and content settings');
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
