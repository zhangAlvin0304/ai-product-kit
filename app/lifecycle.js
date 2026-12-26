'use strict';
const stages = [
  [
    '阶段0',
    '需求定义',
    '界定用户和成功条件',
    '用一个真实任务说明用户遇到的障碍，给出正确结果和不可接受的反例。',
    'discovery',
    'PRD 补全清单',
    '导入资料或完成八项访谈',
    '确定首版范围、目标指标和人工兜底',
    '记录尚未确认的问题与决策人',
  ],
  [
    '阶段1',
    '技术方案',
    '选择一条可验证的实现路径',
    '对比规则、模型与工具调用的成本和局限，明确第一轮可交付范围。',
    'engineering',
    '技术适配声明',
    '选模型、接口与数据存储',
    '拆分后端和前端的迭代计划',
    '约定错误处理、费用和数据隔离',
  ],
  [
    '阶段2-1',
    '后端开发',
    '跑通第一次请求与结果读回',
    '从最小业务闭环开始，保留失败样例与可复现的测试数据。',
    'engineering',
    '本轮技术开发文档',
    '接入模型并校验结构化输出',
    '验证会话隔离、失败恢复和限额',
    '跑自动化测试、模型实测与重启检查',
  ],
  [
    '阶段3-0',
    '交互设计',
    '把执行过程变成可理解的状态',
    '先确定输入、等候、结果与错误恢复路径，对照接口标出可取消的操作。',
    'interface',
    '前端适配声明',
    '整理原型、视觉规范和输入限制',
    '列出状态、异常与空页面',
    '确认手机布局与辅助操作',
  ],
  [
    '阶段3-1',
    '前端开发',
    '用真实接口验证用户路径',
    '检查完整操作、刷新后的历史记录与数据隔离，按轮次迭代。',
    'interface',
    '本轮技术开发文档',
    '验证提交、进度、取消和刷新续接',
    '测试刷新、超时与再次提交',
    '核验类型、构建及桌面和手机截图',
  ],
  [
    '阶段4',
    '部署上线',
    '验证灰度、授权和回滚',
    '评审通过后默认使用本机 Docker，云端部署可选。无需部署时，可从接口或前端迭代直接交付。',
    'operations',
    '上线方案摘要',
    '确认预算、访问权限与回退版本',
    '预览部署清单并配置环境',
    '验证健康检查及用户间的数据边界',
  ],
  [
    '阶段5',
    '交付复盘',
    '让接手人可以独立运行产品',
    '用全新环境复验安装、运行、恢复和回退，标注未验证的依赖和已知限制。',
    'handoff',
    '交接记录',
    '整理安装命令与配置说明',
    '复测关键流程、日志与历史记录',
    '确认负责人、成本与后续迭代',
  ],
];
const $ = (id) => document.getElementById(id);
const text = (s) =>
  String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
let current = null,
  chosen = 0,
  token = null,
  timer;
const group = (s) =>
  s === '完成'
    ? 7
    : s === '阶段3-0'
      ? 3
      : s.startsWith('阶段2-')
        ? 2
        : s.startsWith('阶段3-')
          ? 4
          : stages.findIndex((a) => a[0] === s);
function notify(msg) {
  $('toast').hidden = false;
  $('toast').textContent = msg;
  clearTimeout(timer);
  timer = setTimeout(() => ($('toast').hidden = true), 3500);
}
function quoteName(s) {
  return /^[a-zA-Z0-9_\u4e00-\u9fff.-]+$/.test(s) ? s : "'" + s.replaceAll("'", "'\\''") + "'";
}
function render() {
  const idx = current ? group(current.stage) : -1;
  const step = stages[chosen];
  const name = current?.name || '我的产品';
  const cmd = current
    ? 'bash kit.sh ' +
      (current.status === '待迁移' ? '迁移' : chosen === idx ? '任务' : '状态') +
      ' ' +
      quoteName(name)
    : 'bash kit.sh 工作台';
  $('rail').innerHTML = stages
    .map(
      ([s, title], i) =>
        '<button data-index="' +
        i +
        '" ' +
        (i === chosen ? 'aria-current="step"' : '') +
        '><span>' +
        (current?.accepted.some((x) => group(x) === i) && i < idx ? '✓' : '0' + (i + 1)) +
        '</span>' +
        title +
        (idx === i ? '<i></i>' : '') +
        '</button>',
    )
    .join('');
  $('detail').innerHTML =
    '<div class="top"><span class="chip">' +
    (chosen === idx ? text(current.stage) : step[0]) +
    (chosen === 2 || chosen === 4 ? ' · 可多轮' : chosen === 5 ? ' · 可选' : '') +
    '</span><a href="docs/' +
    step[4] +
    '.md">开发指南 ↗</a></div><h2>' +
    step[2] +
    '</h2><p>' +
    step[3] +
    '</p><ol>' +
    step
      .slice(6)
      .map((t, i) => '<li><b>' + (i + 1) + '</b>' + t + '</li>')
      .join('') +
    '</ol><div class="deliver">本轮交付　<strong>' +
    step[5] +
    '</strong> 与验收记录</div><div class="run"><strong>' +
    (current ? '在工具包根目录运行' : '连接本地项目') +
    '</strong><div class="command"><code>' +
    text(cmd) +
    '</code><button id="copy">复制</button></div></div>' +
    (current && chosen === idx && current.status !== '待迁移'
      ? '<button id="task" class="primary">生成本阶段任务</button>'
      : '');
  $('copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(cmd);
      notify('命令已复制');
    } catch {
      notify('请选中命令后手动复制');
    }
  };
  if ($('task')) $('task').onclick = () => action('task', current.name);
  $('status').innerHTML = current
    ? '<div class="kicker">项目进度</div><h2>' +
      text(current.stage) +
      ' · ' +
      text(current.status) +
      '</h2><p>已验收 ' +
      current.accepted.length +
      ' 轮　需求资料 ' +
      current.brief.length +
      ' 份</p><div class="events">' +
      [
        ...current.errors,
        ...current.events
          .slice(-3)
          .reverse()
          .map((e) => e[1] + ' · ' + e[2]),
      ]
        .slice(0, 5)
        .map((e) => '<p>' + text(e) + '</p>')
        .join('') +
      '</div>'
    : '<div class="kicker">开始开发</div><h2>从第一份需求开始</h2><p>在终端进入工具包目录，运行左侧命令并打开显示的本地网址。也可以双击「开工.command」启动引导。</p><div class="note">此处可浏览流程。连接后可新建产品、生成任务和保存评审。</div>';
  $('review').href = 'review.html' + (current ? '?product=' + encodeURIComponent(name) : '');
  if (current)
    $('hint').textContent = current.review
      ? '已关联评审，含 ' + current.review.items.length + ' 条样本。打开后可更新并同步。'
      : '为当前产品录入需求和样本，再将评审结果同步到项目目录。';
}
async function load(name) {
  if (location.protocol !== 'http:' || location.hostname !== '127.0.0.1') return;
  const res = await fetch('/state');
  const data = await res.json();
  if (!data.token || !data.products) return;
  token = data.token;
  current = data.products.find((a) => a.name === name) || data.products[0];
  $('switch').hidden = false;
  $('conn').textContent = '本地已连接';
  $('projects').innerHTML = data.products
    .map((p) => '<option>' + text(p.name) + '</option>')
    .join('');
  if (current) {
    $('projects').value = current.name;
    chosen = Math.min(6, group(current.stage));
    $('desc').textContent = '选择阶段查看说明。项目进度由自检和人工验收决定。';
    history.replaceState(null, '', '?product=' + encodeURIComponent(current.name));
  }
  render();
}
async function action(op, name) {
  try {
    const res = await fetch('/action', {
      method: 'POST',
      headers: { 'X-Kit': token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ op, name }),
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.error);
    await load(name);
    notify(op === 'task' ? '已写入 docs/本阶段任务.md' : '已创建 ' + name);
  } catch (e) {
    notify(e.message);
  }
}
$('rail').onclick = (e) => {
  const b = e.target.closest('button');
  if (b) {
    chosen = Number(b.dataset.index);
    render();
  }
};
$('create').onclick = () => $('dialog').showModal();
$('cancel').onclick = () => $('dialog').close();
$('dialog').querySelector('form').onsubmit = () => {
  void action('create', $('product').value.trim());
};
$('projects').onchange = (e) => load(e.target.value);
render();
load(new URLSearchParams(location.search).get('product')).catch(() =>
  notify('本地服务未连接，当前可浏览操作指南。'),
);
