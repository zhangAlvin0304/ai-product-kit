'use strict';
const $ = (id) => document.getElementById(id);
const K = window.Kit,
  esc = (s) =>
    String(s).replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    );
const paths = {
  board: 'M3 3h7v10H3z M14 3h7v6h-7z M3 17h7v4H3z M14 13h7v8h-7z',
  brief: 'M5 3h10l4 4v14H5z M14 3v5h5M9 12h6M9 16h4',
  samples: 'M3 5h18v14H3z M3 10h18M10 10v9M3 15h18',
  review: 'M6 5H4v16h16V5h-2 M8 3h8v4H8z M8 14l3 3 5-6',
  down: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  up: 'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5',
  add: 'M4 12h16M12 4v16',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  reset: 'M4 4v6h6 M4 10a8 8 0 1 1 0 5',
  check: 'm5 12 5 5 9-10',
  close: 'm6 6 12 12M6 18 18 6',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3q-1 .4-1 2M12 17v.2',
  flag: 'M4 21V4q4-2 8 0t8 0v10q-4 2-8 0t-8 0',
  box: 'M3 6h7l2 2h9v12H3z',
  target: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2',
  cost: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9 8l3 4 3-4M9 12h6M9 15h6M12 12v5',
  pen: 'M4 16 16 4l4 4L8 20H4z M13 7l4 4',
  alert: 'M12 3 2 21h20L12 3Zm0 7v4m0 3v.1',
  ellipsis: 'M5 12h.1M12 12h.1M19 12h.1',
};
function icon(n, size = 17) {
  return (
    '<svg width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
    paths[n] +
    '"/></svg>'
  );
}
const btn = (id, text, ic, cls = '') =>
  '<button type="button" class="' +
  cls +
  '" data-do="' +
  id +
  '">' +
  (ic ? icon(ic) : '') +
  text +
  '</button>';
const nav = { board: '评测总览', brief: '需求定义', samples: '样本复核', review: '发布评审' };
const labels = { match: '一致', risk: '高风险漏转', miss: '结果不符', extra: '多转人工' };
const linked =
  location.protocol === 'http:' && location.hostname === '127.0.0.1'
    ? new URLSearchParams(location.search).get('product')
    : null;
const key = 'apk.workspace.1' + (linked ? ':' + linked : '');
let linkToken = null;
let originalReview = null,
  reviewVersion = null,
  conflict = false;
let p = K.blank(),
  page = 'brief',
  filter = 'all',
  saved = '仅当前页面',
  dirty = false,
  timer;
try {
  const snapshot = localStorage.getItem(key);
  if (snapshot) {
    p = K.validate(JSON.parse(snapshot));
    if (p.items.length) page = 'board';
    saved = '本地已保存';
  } else saved = '本地工作区';
} catch {}
function toast(s) {
  $('toast').textContent = s;
  $('toast').hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($('toast').hidden = true), 3500);
}
function persist() {
  try {
    localStorage.setItem(key, JSON.stringify(p));
    localStorage.setItem(key + '.saved', String(Date.now()));
    saved = '本地已保存';
  } catch {
    saved = '请导出备份';
    toast('浏览器未能保存，请导出项目 JSON');
  }
  dirty = false;
}
const badge = (s, cls = '') => '<span class="badge ' + cls + '">' + esc(s) + '</span>';
const pct = (v) => K.fmt(v, '%');
const money = (v) => (v == null ? '—' : '¥' + K.fmt(v, '', 3));
function render() {
  const x = K.assess(p);
  $('pages').innerHTML = Object.entries(nav)
    .map(([k, n]) => btn(k, n, k, k === page ? 'active' : ''))
    .join('');
  $('pages').querySelector('.active').setAttribute('aria-current', 'page');
  $('files').innerHTML =
    '<div class="group">数据管理</div>' +
    btn('new', '新建项目', 'add') +
    btn('import', '导入项目', 'up') +
    btn('save', '导出 JSON', 'down') +
    (linked ? '' : btn('reset', '载入示例', 'reset')) +
    btn('help', '使用说明', 'help') +
    (linked ? btn('sync', '同步到产品', 'up') : '') +
    btn('home', '返回开发流程', 'box');
  $('crumb').innerHTML =
    icon('box') + '<span>' + esc(p.name) + '</span><i>/</i><b>' + nav[page] + '</b>';
  $('actions').innerHTML =
    '<small><i></i>' +
    saved +
    '</small>' +
    btn('manage', '项目', 'box', 'mobile') +
    btn('report', '导出评审', 'down', 'primary');
  const title = {
    board: x.a ? '方案对比' : '评测总览',
    brief: '需求定义',
    samples: '样本复核',
    review: '发布评审',
  }[page];
  const subtitle = {
    board: '查看本轮样本的质量、耗时和运行成本。',
    brief: '写下本轮要解决的问题、成功标准和交付范围。',
    samples: '按样本记录预期、实际结果、耗时和单次成本。',
    review: '对候选方案应用发布条件。工作台只生成评审建议。',
  }[page];
  const right = {
    board: btn('review', '发布条件', 'review') + btn('add', '新增样本', 'add', 'primary'),
    brief: btn('prompt', '导出开发任务', 'down'),
    samples: btn('add', '新增样本', 'add', 'primary'),
    review: btn('board', '查看总览', 'board'),
  };
  $('main').innerHTML =
    '<div class="heading"><div><div class="headline"><h1>' +
    title +
    '</h1>' +
    badge(p.demo ? '模拟数据' : '项目数据', 'blue') +
    '</div><p>' +
    subtitle +
    '</p></div><div class="buttons">' +
    right[page] +
    '</div></div>' +
    { board: dashboard, samples: listView, brief: briefView, review: reviewView }[page](x);
  if (page === 'brief') applyOptions();
}
function applyOptions() {
  const form = $('brief');
  if (!form) return;
  for (const [key, toggle] of [
    ['baseline', 'paired'],
    ['review', 'riskEnabled'],
  ]) {
    const input = form.elements.namedItem(key);
    input.disabled = !form.elements.namedItem(toggle).checked;
    input.closest('label').hidden = input.disabled;
    if (!input.disabled && !input.value.trim())
      input.value = key === 'baseline' ? '现有流程' : '人工复核';
  }
}
$('main').addEventListener('change', (e) => {
  if (['paired', 'riskEnabled'].includes(e.target.name)) applyOptions();
});
function dashboard({ a, b, rules, state, blocked }) {
  function delta(k, suffix, scale = 1, digits = 1) {
    if (!a) return k === 'accuracy' ? b.match + ' / ' + b.n + ' 条一致' : esc(p.candidate);
    if (a[k] === null || b[k] === null) return '暂无可比数据';
    const d = (b[k] - a[k]) * scale;
    return '较基线 ' + (d > 0 ? '+' : '') + K.fmt(d, suffix, digits);
  }
  const stats = [
    ['target', '标签一致率', pct(b.accuracy), delta('accuracy', ' 个百分点'), ''],
    [
      'flag',
      '高风险漏转',
      b.high ? b.missed + '<small> / ' + b.high + ' 条</small>' : '—',
      b.high ? delta('missed', ' 条') : '暂无高风险样本',
      b.missed ? 'orange' : '',
    ],
    [
      'clock',
      'P95 耗时',
      b.n ? K.fmt(b.latency, '', 2) + '<small> ms</small>' : '—',
      delta('latency', ' ms', 1, 2),
      'purple',
    ],
    ['cost', '千次成本', money(b.cost), delta('cost', ' 元', 1, 3), 'green'],
  ];
  const bars = [
    ['accuracy', '标签一致率'],
    ['coverage', '自动覆盖率'],
    ['precision', '自动判定准确率'],
    ['recall', '高风险召回率'],
  ];
  if (!p.riskEnabled) {
    stats[1] = ['flag', '结果不符', String(b.n - b.match), b.n + ' 条样本', ''];
    bars.splice(1);
  }
  const row = (v) =>
    '<div class="track"><div><i style="width:' +
    (v || 0) +
    '%"></i></div><b>' +
    pct(v) +
    '</b></div>';
  const errors = p.items.filter((r) => r.expected !== r.b.label);
  return (
    '<section class="cards">' +
    stats
      .map(
        ([ic, label, val, d, tone]) =>
          '<article class="card kpi ' +
          tone +
          '"><div><span>' +
          label +
          '</span><i>' +
          icon(ic, 18) +
          '</i></div><strong>' +
          val +
          '</strong><p>' +
          d +
          '</p></article>',
      )
      .join('') +
    '</section>' +
    '<section class="pair"><article class="card chart"><div class="cardtitle"><h2>质量指标</h2>' +
    btn('help', '指标口径', 'help', 'link') +
    '</div>' +
    '<div class="legend">' +
    (a ? '<span class="baseline">A · ' + esc(p.baseline) + '</span><span>B · ' : '<span>') +
    esc(p.candidate) +
    '</span></div>' +
    bars
      .map(
        ([k, label]) =>
          '<div class="chartrow"><span>' +
          label +
          '</span><div>' +
          (a ? row(a[k]) : '') +
          row(b[k]) +
          '</div></div>',
      )
      .join('') +
    '</article><article class="card decision"><div class="cardtitle"><h2>发布建议</h2>' +
    badge(state, blocked ? 'orange' : p.demo ? 'blue' : '') +
    '</div>' +
    '<p class="reason">' +
    (b.missed
      ? '有 ' + b.missed + ' 条应转人工的样本被自动处理。'
      : !b.n
        ? '从录入第一条样本开始。'
        : p.demo
          ? '模拟数据仅用于体验评审流程。'
          : '查看各项条件并核对人工确认记录。') +
    '</p>' +
    rules
      .map(
        ([k, ok, d]) =>
          '<div class="criterion"><span class="' +
          (ok === true ? 'pass' : ok === null ? 'unknown' : 'fail') +
          '">' +
          icon(ok ? 'check' : ok === null ? 'ellipsis' : 'close', 13) +
          '</span><b>' +
          k +
          '</b><em>' +
          d +
          '</em></div>',
      )
      .join('') +
    btn('review', '查看发布评审 &nbsp; →', '', 'go') +
    '</article></section>' +
    '<section class="card cases"><div class="cardtitle"><h2>候选方案错例 <small>' +
    errors.length +
    ' / ' +
    b.n +
    '</small></h2>' +
    btn('samples', '查看全部样本 &nbsp; →', '', 'link') +
    '</div>' +
    table(errors.slice(0, 4), '当前没有错例') +
    '</section>'
  );
}
function table(items, empty) {
  if (!items.length)
    return (
      '<p class="empty">' + (p.items.length ? empty : '尚未录入样本，请点击“新增样本”。') + '</p>'
    );
  return (
    '<div class="overflow"><table><thead><tr><th>样本输入</th><th>预期标签</th>' +
    (p.mode === 'paired' ? '<th>A · 基线</th><th>B · 候选</th>' : '<th>实际结果</th>') +
    '<th>判定</th><th></th></tr></thead><tbody>' +
    items
      .map((r) => {
        const i = p.items.indexOf(r),
          type = K.kind(r, 'b', p.riskEnabled ? p.review : null);
        return (
          '<tr><td><button type="button" data-do="edit-' +
          i +
          '" title="' +
          esc(r.text) +
          '"><small>' +
          esc(r.id) +
          '</small><span>' +
          esc(r.text) +
          '</span></button></td><td>' +
          esc(r.expected) +
          '</td><td>' +
          (r.a ? esc(r.a.label) + '</td><td>' : '') +
          esc(r.b.label) +
          '</td><td>' +
          badge(labels[type], type === 'match' ? 'good' : type === 'risk' ? 'orange' : 'gold') +
          '</td><td>' +
          btn('edit-' + i, '复核', '', 'link') +
          '</td></tr>'
        );
      })
      .join('') +
    '</tbody></table></div>'
  );
}
function listView() {
  const items = p.items.filter(
    (r) =>
      filter === 'all' ||
      (filter === 'bad'
        ? r.expected !== r.b.label
        : filter === K.kind(r, 'b', p.riskEnabled ? p.review : null)),
  );
  return (
    '<section class="card cases"><div class="cardtitle"><div class="filters">' +
    [
      ['all', '全部'],
      ['bad', '候选错例'],
      ...(p.riskEnabled ? [['risk', '高风险漏转']] : []),
      ['match', '一致'],
    ]
      .map(([k, n]) => btn('filter-' + k, n, '', filter === k ? 'chosen' : ''))
      .join('') +
    '</div><small>' +
    items.length +
    ' 条</small></div>' +
    table(items, '没有符合条件的样本') +
    '</section>'
  );
}
function field(label, k, v = '', mode = 'text', help = '') {
  const t =
    mode === 'area'
      ? '<textarea name="' + k + '" rows="3" maxlength="3000">' + esc(v) + '</textarea>'
      : '<input name="' +
        k +
        '" type="' +
        mode +
        '" value="' +
        esc(v) +
        '" ' +
        (mode === 'number' ? 'min="0" step="any"' : 'maxlength="60"') +
        ' required>';
  return '<label>' + label + t + (help ? '<small>' + help + '</small>' : '') + '</label>';
}
const briefFields = {
  name: '产品名称',
  owner: '评审负责人',
  audience: '目标用户',
  problem: '当前流程与痛点',
  goal: '目标及衡量方式',
  scope: '本期范围',
  excluded: '暂缓事项',
  fallback: '异常与回退策略',
  baseline: '基线方案 A',
  candidate: '待评方案',
  review: '人工复核标签',
  evidence: '评测集来源与日期',
  rollout: '试点计划与停止条件',
};
function briefView() {
  return (
    '<form class="card form" id="brief"><h2>产品决策记录</h2><p>默认评估一个方案。已有样本时保留原评测模式。</p>' +
    '<div class="review-options"><label class="tick"><input type="checkbox" name="paired" ' +
    (p.mode === 'paired' ? 'checked ' : '') +
    (p.items.length ? 'disabled' : '') +
    '>与基线对比</label>' +
    '<label class="tick"><input type="checkbox" name="riskEnabled" ' +
    (p.riskEnabled ? 'checked' : '') +
    '>检查高风险转人工</label></div><div class="grid">' +
    Object.entries(briefFields)
      .map(([k, n]) =>
        field(
          n,
          k,
          p[k],
          ['name', 'baseline', 'candidate', 'review', 'owner'].includes(k) ? 'text' : 'area',
          k === 'review' ? '与预期标签精确匹配。请统一标签写法。' : '',
        ),
      )
      .join('') +
    '</div><div class="formfoot"><button class="primary">保存需求</button></div></form>'
  );
}
function reviewView(x) {
  return (
    '<form id="review" class="card form"><div class="cardtitle"><h2>候选方案准入条件</h2>' +
    badge(x.state, x.blocked ? 'orange' : 'blue') +
    '</div><p>' +
    (p.riskEnabled ? '至少一条应转人工样本，且高风险漏转必须为零。' : '') +
    '在评测前约定下列阈值。</p><div class="grid">' +
    [
      ['accuracy', '最低一致率 (%)'],
      ['latency', '最高 P95 耗时 (ms)'],
      ['cost', '最高千次成本 (元)'],
      ['minimum', '最低样本数 (条)'],
    ]
      .map(([k, v]) => field(v, k, p.limits[k], 'number'))
      .join('') +
    '</div><h2>人工确认</h2><p>修改需求、阈值或样本会清空之前的确认。请保存更改后再逐项复核。</p>' +
    K.CHECKS.map(
      (v, i) =>
        '<label class="tick"><input type="checkbox" name="check' +
        i +
        '" ' +
        (p.checks[i] ? 'checked' : '') +
        '>' +
        v +
        '</label>',
    ).join('') +
    (x.gaps.length
      ? '<p>请先补齐需求中的' + x.gaps.map((k) => briefFields[k]).join('、') + '。</p>'
      : '') +
    '<div class="formfoot">' +
    btn('brief', '查看需求', '', 'link') +
    '<button class="primary">保存评审</button></div></form>'
  );
}
$('dialog').addEventListener('close', () => {
  if (!$('dialog').open) $('dialog').replaceChildren();
});
function dialog(title, html) {
  if ($('dialog').open) $('dialog').close();
  $('dialog').innerHTML =
    '<div class="cardtitle"><h2 id="dlgtitle">' +
    title +
    '</h2><button type="button" aria-label="关闭" data-do="close">' +
    icon('close') +
    '</button></div>' +
    html;
  $('dialog').showModal();
}
function edit(i) {
  const r = p.items[i],
    run = (n, k) =>
      '<section><h3>' +
      (p.mode === 'paired' ? k.toUpperCase() + ' · ' : '') +
      esc(n) +
      '</h3>' +
      field('输出标签', k, r?.[k].label) +
      '<div class="grid">' +
      field('耗时 (ms)', k + 'ms', r?.[k].ms, 'number') +
      field('单次成本 (元)', k + 'yuan', r?.[k].yuan, 'number') +
      '</div></section>';
  dialog(
    r ? '复核样本 · ' + esc(r.id) : '新增样本',
    '<form id="item" data-row="' +
      i +
      '">' +
      field('输入内容', 'text', r?.text, 'area') +
      field(
        '预期标签',
        'expected',
        r?.expected,
        'text',
        p.riskEnabled ? '高风险样本填写“' + esc(p.review) + '”。' : '',
      ) +
      '<div class="grid comparison">' +
      (p.mode === 'paired' ? run(p.baseline, 'a') : '') +
      run(p.candidate, 'b') +
      '</div>' +
      field('复盘笔记（可选）', 'note', r?.note, 'area') +
      '<div class="formfoot">' +
      (r ? btn('remove-' + i, '删除样本', '', 'danger') : '') +
      '<button class="primary">保存样本</button></div></form>',
  );
}
function guide() {
  dialog(
    '使用说明与指标口径',
    '<div class="guide"><p>先填需求，再记录样本和结果。可在需求定义里启用基线对比和高风险检查。演示项目使用虚构数据，新增或编辑样本后仍属于演示。新项目请从“新建项目”开始。</p>' +
      '<dl>' +
      [
        ['标签一致率', '与预期标签相同的输出数 ÷ 全部样本数。按标签文本精确匹配。'],
        ['自动覆盖率', '未转人工的输出数 ÷ 全部样本数。'],
        ['自动判定准确率', '自动处理且标签正确的数量 ÷ 自动处理数量。'],
        ['高风险召回率', '应该转人工且实际转人工的数量 ÷ 应转人工的数量。漏转一条即暂停。'],
        [
          '耗时和成本',
          'P95 取耗时升序第 ⌈0.95 × 样本数⌉ 位。千次成本按平均单次成本乘 1000 估算。无分母时指标显示为“—”。',
        ],
      ]
        .map(([k, v]) => '<dt>' + k + '</dt><dd>' + v + '</dd>')
        .join('') +
      '</dl><p>页面会尝试把最近保存的项目保存在当前浏览器。切换项目或换设备前请导出 JSON。导出评审生成 Markdown 记录，导出开发任务生成可交给研发的需求说明。</p></div>',
  );
}
function download(body, file, mime) {
  const url = URL.createObjectURL(new Blob([body], { type: mime + ';charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = file;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function exportFile(mode) {
  const name = p.name.replace(/[^\p{L}\p{N}_-]+/gu, '-') || 'project';
  if (mode === 'save')
    return download(JSON.stringify(p, null, 2), name + '.json', 'application/json');
  if (mode === 'report') return download(K.report(p), name + '-评审.md', 'text/markdown');
  const brief = Object.entries(briefFields)
    .filter(
      ([k]) => !(k === 'baseline' && p.mode === 'single') && !(k === 'review' && !p.riskEnabled),
    )
    .map(([k, v]) => '- ' + v + '　' + (p[k] || '待澄清'))
    .join('\n');
  const task = [
    '# 开发任务 · ' + p.name,
    p.demo ? '模拟需求，供演练。' : '根据已确认的需求执行。',
    '## 需求输入',
    brief,
    '## 实现顺序',
    '1. 确认数据来源、输出和回退路径。先处理一个脱敏输入，提供可复现的启动方式。\n2. 运行已选择的方案。保存结果、耗时和费用，用样本编号关联。\n3. 检查缺失字段、超时、重复提交、越权和依赖中断，确认能恢复原有流程。\n4. 按下列条件提交评审，记录未通过的样本、修改内容和复测结果。实际发布需负责人另行批准。',
    '## 验收要求',
    '- 至少 ' +
      p.limits.minimum +
      ' 条样本' +
      (p.riskEnabled ? '，包含应转人工的输入，漏转为零' : '') +
      '。\n- 一致率至少 ' +
      p.limits.accuracy +
      '%，P95 耗时不超过 ' +
      p.limits.latency +
      ' ms，千次成本不超过 ' +
      p.limits.cost +
      ' 元。\n- 交付产品说明、测试输入与期望输出、实际结果、回退步骤。',
  ];
  download(task.join('\n\n'), name + '-开发任务.md', 'text/markdown');
}
function change(next) {
  const valid = K.validate(next);
  if (!confirm('将替换当前工作区。需要保留原项目时请先导出 JSON。继续吗？')) return;
  p = valid;
  filter = 'all';
  persist();
  page = p.items.length ? 'board' : 'brief';
  render();
  scrollTo(0, 0);
}
async function route(id) {
  if (id === 'close') {
    $('dialog').close();
    return;
  }
  if (id === 'help') {
    guide();
    return;
  }
  if (id === 'home') {
    location.href = 'index.html' + (linked ? '?product=' + encodeURIComponent(linked) : '');
    return;
  }
  if (id === 'sync') {
    if (!linkToken || dirty || p.demo || p.name !== linked) {
      toast('请先保存非演示项目，名称须为 ' + linked);
      return;
    }
    if (!p.goal.trim() || !p.problem.trim()) {
      toast('请先在需求定义中填写问题和目标');
      return;
    }
    if (conflict) {
      toast('文件与草稿冲突。请导出草稿，重新打开并载入项目后再合并。');
      return;
    }
    const payload = JSON.stringify({ op: 'review', name: linked, data: p, base: reviewVersion });
    if (new Blob([payload]).size > 24 * 1024 * 1024) {
      toast('同步超过 24 MB，请拆分样本');
      return;
    }
    if (!confirm('将评审记录和需求写入 ' + linked + '，并替换该项目上次同步的文件？')) return;
    try {
      const response = await fetch('/action', {
        method: 'POST',
        headers: { 'X-Kit': linkToken, 'Content-Type': 'application/json' },
        body: payload,
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error);
      originalReview = result.product.review;
      reviewVersion = result.product.version;
      toast('已同步 · ' + result.msg);
    } catch (e) {
      toast(e.message);
    }
    return;
  }
  if (id === 'manage') {
    dialog('项目管理', '<div class="filemenu">' + $('files').innerHTML + '</div>');
    return;
  }
  if (dirty && ['report', 'prompt', 'save'].includes(id)) {
    toast('请先保存当前更改，再导出。');
    return;
  }
  if (dirty && id in nav && !confirm('离开会放弃本页尚未保存的改动。继续吗？')) return;
  if ($('dialog').open && !id.startsWith('remove-')) $('dialog').close();
  if (Object.hasOwn(nav, id)) {
    page = id;
    filter = 'all';
    dirty = false;
    render();
    scrollTo(0, 0);
  } else if (['report', 'prompt', 'save'].includes(id)) exportFile(id);
  else if (id === 'add') edit(-1);
  else if (id.startsWith('edit-')) edit(Number(id.slice(5)));
  else if (id.startsWith('remove-')) {
    if (!confirm('从本次评测中删除这条样本？')) return;
    p.items.splice(Number(id.slice(7)), 1);
    p.checks.fill(false);
    persist();
    $('dialog').close();
    render();
  } else if (id.startsWith('filter-')) {
    filter = id.slice(7);
    render();
  } else if (id === 'reset') change(K.sample());
  else if (id === 'new') change({ ...K.blank(), name: linked || '新产品' });
  else if (id === 'import') $('importer').click();
}
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-do]');
  if (el) route(el.dataset.do);
});
$('main').addEventListener('input', () => {
  dirty = true;
});
$('importer').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  try {
    if (f.size > 24 * 1024 * 1024) throw Error('文件过大，请使用 24 MB 以内的 JSON 文件');
    change(JSON.parse(await f.text()));
  } catch (err) {
    toast(err instanceof SyntaxError ? '无法读取 JSON，请核对文件内容' : err.message);
  }
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  const form = e.target,
    data = Object.fromEntries(new FormData(form)),
    n = structuredClone(p);
  let msg = '已保存';
  if (form.id === 'brief') {
    if (!p.items.length) n.mode = data.paired ? 'paired' : 'single';
    n.riskEnabled = !!data.riskEnabled;
    if (
      p.riskEnabled &&
      !n.riskEnabled &&
      !confirm('将取消高风险漏转阻断，并清空人工确认。确定该项目无需转人工规则？')
    )
      return;
    for (const k in briefFields) if (k in data) n[k] = data[k];
    if (JSON.stringify(n) !== JSON.stringify(p)) n.checks.fill(false);
  }
  if (form.id === 'review') {
    for (const k in n.limits) n.limits[k] = Number(data[k]);
    if (JSON.stringify(n.limits) !== JSON.stringify(p.limits)) {
      n.checks.fill(false);
      msg = '阈值已更新，请重新确认各项检查';
    } else n.checks = K.CHECKS.map((_, i) => data['check' + i] === 'on');
  }
  if (form.id === 'item') {
    const i = Number(form.dataset.row);
    const run = (k) => ({
      label: data[k],
      ms: Number(data[k + 'ms']),
      yuan: Number(data[k + 'yuan']),
    });
    const row = {
      id: n.items[i]?.id || 'S' + Date.now(),
      text: data.text,
      expected: data.expected,
      note: data.note,
      ...(p.mode === 'paired' ? { a: run('a') } : {}),
      b: run('b'),
    };
    if (i === -1) n.items.push(row);
    else n.items[i] = row;
    if (JSON.stringify(n) !== JSON.stringify(p)) n.checks.fill(false);
  }
  try {
    p = K.validate(n);
  } catch (err) {
    const area = form.querySelector('.error') || form.appendChild(document.createElement('p'));
    area.className = 'error';
    area.textContent = err.message;
    area.scrollIntoView({ block: 'nearest' });
    return;
  }
  persist();
  if ($('dialog').open) $('dialog').close();
  render();
  if (saved === '本地已保存') toast(msg);
});
window.addEventListener('beforeunload', (ev) => {
  if (dirty) {
    ev.preventDefault();
    ev.returnValue = '';
  }
});
render();
if (linked) {
  (async () => {
    try {
      const data = await (await fetch('/state')).json();
      const current = data.products.find((x) => x.name === linked);
      if (!current) throw Error();
      linkToken = data.token;
      originalReview = current.review;
      reviewVersion = current.version;
      if (!p.items.length) {
        page = 'brief';
        render();
      }
      if (
        !localStorage.getItem(key) ||
        (originalReview &&
          JSON.stringify(p) !== JSON.stringify(originalReview) &&
          confirm(
            '项目文件（' +
              new Date(current.modified).toLocaleString() +
              '）与浏览器草稿（' +
              (localStorage.getItem(key + '.saved')
                ? new Date(Number(localStorage.getItem(key + '.saved'))).toLocaleString()
                : '时间未知') +
              '）不同。差异字段：' +
              Object.keys(p)
                .filter((k) => JSON.stringify(p[k]) !== JSON.stringify(originalReview[k]))
                .join('、') +
              '。项目目标：' +
              originalReview.goal.slice(0, 100) +
              '。草稿目标：' +
              p.goal.slice(0, 100) +
              '。确定载入项目，取消则保留草稿并暂停同步。',
          ))
      ) {
        p = K.validate(originalReview || { ...K.blank(), name: linked });
        page = p.items.length ? 'board' : 'brief';
        persist();
        render();
      } else if (originalReview && JSON.stringify(p) !== JSON.stringify(originalReview)) {
        conflict = true;
        toast('已保留草稿，请导出后手动合并项目版本');
      }
    } catch {
      toast('未连接到产品，请确认本地工作台正在运行');
    }
  })();
}
