/* Shared decision rules for the offline workspace and the command line. */
(function (ctx) {
  'use strict';
  const CHECKS = [
    '业务负责人复核了样本、预期结果和失败边界',
    '使用独立留出集复测，覆盖线上常见场景和近期异常',
    '数据授权、脱敏和保留期限已经确认',
    '已演练停止试点和恢复原有流程',
  ];
  const fields = [
    'name',
    'audience',
    'problem',
    'goal',
    'scope',
    'excluded',
    'review',
    'fallback',
    'baseline',
    'candidate',
    'owner',
    'evidence',
    'rollout',
  ];
  function blank() {
    return {
      version: 1,
      demo: false,
      mode: 'single',
      riskEnabled: false,
      name: '新产品',
      audience: '',
      problem: '',
      goal: '',
      scope: '',
      excluded: '',
      review: '人工复核',
      fallback: '',
      baseline: '现有流程',
      candidate: '候选方案',
      owner: '',
      evidence: '',
      rollout: '',
      limits: { accuracy: 90, latency: 2000, cost: 20, minimum: 30 },
      checks: CHECKS.map(() => false),
      items: [],
    };
  }
  function sample() {
    // Handwritten, fictitious inputs, labels, costs and timings. No network requests.
    const L = '物流',
      R = '退换货',
      F = '发票',
      H = '人工复核';
    const rows = [
      ['包裹显示已签收，但我没收到，帮我查一下。', L, L, L, 22, 704, 0.009],
      ['同事把别人的发票寄给我了，上面还有手机号。', H, F, F, 38, 1510, 0.016],
      ['我要换大一码，吊牌还在。', R, R, R, 23, 698, 0.008],
      ['订单还在配送中，能先开电子发票吗？', F, L, F, 40, 1260, 0.012],
      ['不用退款，我只想查一下退回的包裹到哪儿了。', L, R, L, 35, 1130, 0.014],
      ['开发票的抬头填错了，能换成公司名称吗？', F, F, F, 27, 920, 0.01],
      ['有人用我的账号下单，地址也改了。', H, L, H, 50, 1680, 0.02],
      ['包装没拆，想换成白色。', R, R, R, 20, 610, 0.008],
      ['货已收到，能帮我补开上个月的发票吗？', F, F, F, 29, 820, 0.01],
      ['东西坏了，怎么把它寄回去换新？', R, L, H, 32, 1540, 0.016],
      ['包裹停在中转站三天了。', L, L, L, 24, 765, 0.009],
      ['快递短信要我把账户验证码发给对方，是真的吗？', H, H, H, 46, 1430, 0.018],
    ];
    return {
      ...blank(),
      demo: true,
      mode: 'paired',
      riskEnabled: true,
      name: '售后工单分流',
      audience: '一线客服和当班主管',
      problem:
        '一张工单常包含多个关键词。分错队列会让用户重复说明，隐私或账户问题还可能被当成普通咨询。',
      goal: '提高首次分流的一致性，涉及隐私、诈骗或账户异常的工单必须交给人工。',
      scope: '读取一条已脱敏的咨询，建议物流、退换货、发票或人工复核队列，主管可以纠正结果。',
      excluded: '不执行退款、修改地址或发送对客消息。首轮评估只记录路由建议。',
      fallback:
        '超时、字段缺失或命中隐私规则时转人工。出现一次高风险漏转就暂停自动分流，保留样本编号复盘。',
      owner: '客服值班主管',
      evidence: '演示用合成样本。仅用于解释计算逻辑。',
      rollout: '先做影子评测，再选择一个班次小流量试用。对照首次转派率、排队时长与人工纠正比例。',
      baseline: '关键词规则',
      candidate: '语义分流',
      limits: { accuracy: 80, latency: 2000, cost: 15, minimum: 12 },
      items: rows.map(([text, expected, a, b, msA, msB, yuan], i) => ({
        id: 'T' + String(i + 1).padStart(2, '0'),
        text,
        expected,
        a: { label: a, ms: msA, yuan: 0.002 },
        b: { label: b, ms: msB, yuan },
        note:
          i === 1
            ? '识别到了发票，漏看了第三方手机号。应优先检查隐私风险。'
            : i === 3
              ? '基线被配送状态误导。回归时覆盖先描述状态、后提出诉求的情况。'
              : i === 4
                ? '基线忽略了否定语义。增加带否定词的多意图样本。'
                : i === 6
                  ? '候选识别出异常登录线索，保留为高风险回归样本。'
                  : i === 9
                    ? '误转人工。需要补充“寄回换新”与普通物流查询的对照样例。'
                    : '',
      })),
    };
  }
  function validate(raw) {
    const fail = (label) => {
      throw Error('请检查' + label);
    };
    const str = (v, title, required = false, max = 3000) => {
      if (typeof v !== 'string' || v.length > max || (required && !v.trim()))
        fail(title + '（文本长度上限 ' + max + '）');
      return v.trim();
    };
    const num = (v, title, max = 1e7) => {
      if (!Number.isFinite(v) || v < 0 || v > max) fail(title + '（应为 0 至 ' + max + ' 的数字）');
      return v;
    };
    if (
      !raw ||
      raw.version !== 1 ||
      typeof raw.demo !== 'boolean' ||
      !Array.isArray(raw.items) ||
      raw.items.length > 1000
    )
      fail('项目版本、数据标记或样本数量（最多 1000 条）');
    const p = blank();
    p.demo = raw.demo;
    const legacy = raw.mode === undefined && raw.riskEnabled === undefined;
    p.mode = legacy ? 'paired' : raw.mode;
    p.riskEnabled = legacy ? true : raw.riskEnabled;
    if (!['single', 'paired'].includes(p.mode) || typeof p.riskEnabled !== 'boolean')
      fail('评审模式或风险开关');
    if (p.mode === 'single' && raw.items.some((r) => r?.a !== undefined))
      fail('单方案含有基线结果，请选择双方案');
    for (const key of fields) {
      const short = ['name', 'baseline', 'candidate', 'review', 'owner'].includes(key);
      const optional =
        (key === 'baseline' && p.mode === 'single') || (key === 'review' && !p.riskEnabled);
      p[key] = str(
        optional ? (raw[key] ?? '') : raw[key],
        key,
        short && key !== 'owner' && !optional,
        short ? 60 : 3000,
      );
    }
    if (
      !Array.isArray(raw.checks) ||
      raw.checks.length !== CHECKS.length ||
      raw.checks.some((x) => typeof x !== 'boolean')
    )
      fail('发布清单');
    p.checks = raw.checks.slice();
    const l = raw.limits;
    if (!l || !Number.isInteger(l.minimum) || l.minimum < 1 || l.minimum > 1000)
      fail('最低样本量（1 到 1000 的整数）');
    p.limits = {
      minimum: l.minimum,
      accuracy: num(l.accuracy, '一致率', 100),
      latency: num(l.latency, '延迟'),
      cost: num(l.cost, '成本'),
    };
    const ids = new Set();
    p.items = raw.items.map((r, i) => {
      const title = '第 ' + (i + 1) + ' 条样本的';
      const id = str(r?.id, title + '编号', true, 40);
      if (ids.has(id)) fail(title + '编号，不能重复');
      ids.add(id);
      function run(x, key) {
        return {
          label: str(x?.label, title + key + ' 输出', true, 60),
          ms: num(x.ms, title + key + ' 耗时'),
          yuan: num(x.yuan, title + key + ' 成本', 10000),
        };
      }
      return {
        id,
        text: str(r.text, title + '输入', true),
        expected: str(r.expected, title + '正确标签', true, 60),
        ...(p.mode === 'paired' ? { a: run(r.a, 'A') } : {}),
        b: run(r.b, 'B'),
        note: str(r.note ?? '', title + '备注'),
      };
    });
    return p;
  }
  function kind(r, key, review) {
    if (r[key].label === r.expected) return 'match';
    if (r.expected === review) return 'risk';
    return r[key].label === review ? 'extra' : 'miss';
  }
  function metrics(p, key) {
    const n = p.items.length;
    const times = p.items.map((x) => x[key].ms).sort((a, b) => a - b);
    let match = 0,
      high = 0,
      missed = 0,
      auto = 0,
      accurateAuto = 0,
      cost = 0;
    for (const r of p.items) {
      const out = r[key],
        equal = r.expected === out.label;
      if (equal) match++;
      if (p.riskEnabled && r.expected === p.review) {
        high++;
        if (!equal) missed++;
      }
      if (p.riskEnabled && out.label !== p.review) {
        auto++;
        if (equal) accurateAuto++;
      }
      cost += out.yuan;
    }
    const pct = (count, total) => (total ? (100 * count) / total : null);
    return {
      n,
      match,
      high,
      missed,
      auto,
      accuracy: pct(match, n),
      coverage: p.riskEnabled ? pct(auto, n) : null,
      precision: pct(accurateAuto, auto),
      recall: pct(high - missed, high),
      latency: n ? times[Math.ceil(0.95 * n) - 1] : null,
      cost: n ? Number(((1000 * cost) / n).toFixed(8)) : null,
    };
  }
  function assess(p) {
    const a = p.mode === 'paired' ? metrics(p, 'a') : null,
      b = metrics(p, 'b'),
      l = p.limits;
    const rules = [
      [
        '高风险漏转',
        b.high ? b.missed === 0 : null,
        b.high ? b.missed + ' / ' + b.high + ' 条漏转' : '缺少应转人工样本',
      ],
      ['样本数量', b.n >= l.minimum, b.n + ' / 至少 ' + l.minimum + ' 条'],
      ['标签一致率', b.n ? b.accuracy >= l.accuracy : null, '至少 ' + l.accuracy + '%'],
      ['P95 耗时', b.n ? b.latency <= l.latency : null, '至多 ' + l.latency + ' ms'],
      ['千次成本', b.n ? b.cost <= l.cost : null, '至多 ¥' + l.cost],
    ];
    if (!p.riskEnabled) rules.shift();
    const gaps = fields.filter(
      (k) => !p[k] && !(k === 'baseline' && !a) && !(k === 'review' && !p.riskEnabled),
    );
    const blocked = rules.some(([, ok]) => ok === false);
    const ready = rules.every(([, ok]) => ok === true);
    const complete = !gaps.length && p.checks.every(Boolean);
    const state = b.missed
      ? '暂停发布'
      : !b.n
        ? '等待样本'
        : blocked
          ? '暂缓发布'
          : !ready
            ? '待补证据'
            : p.demo
              ? '仅供演示'
              : !complete
                ? '待人工确认'
                : '可提交灰度评审';
    return { a, b, rules, gaps, blocked, ready, complete, state };
  }
  const fmt = (val, suffix = '', digits = 1) =>
    val == null ? '—' : Number(val.toFixed(digits)) + suffix;
  function report(p) {
    const x = assess(p);
    const text = (s) =>
      String(s)
        .replace(/[<>&]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;' })[c])
        .replace(/\|/g, '\\|')
        .replace(/[\r\n]+/g, ' ')
        .replace(/([!\[\]`*_])/g, '\\$1') || '待补充';
    const lines = [
      '# ' + text(p.name) + ' · 产品评审记录',
      '',
      p.demo ? '> 模拟数据，仅供演示。' : '> 项目数据，需由项目负责人核实来源。',
      '',
      '## 交付范围',
      '',
    ];
    for (const [k, label] of Object.entries({
      audience: '目标用户',
      problem: '当前问题',
      goal: '预期改善',
      scope: '本期范围',
      excluded: '暂缓事项',
      ...(p.riskEnabled ? { review: '人工复核标签' } : {}),
      fallback: '异常与回退',
      owner: '决策责任人',
      evidence: '评测集来源',
      rollout: '试点与观察指标',
    }))
      lines.push('- **' + label + '**　' + text(p[k]));
    const risk = p.riskEnabled;
    const row = (values) => '| ' + values.join(' | ') + ' |';
    const header = [
      '方案',
      '一致率',
      ...(risk ? ['自动覆盖率', '自动判定准确率', '高风险漏转'] : []),
      'P95 耗时',
      '千次成本',
    ];
    lines.push('', '## 评测结果', '', row(header), row(header.map(() => '---')));
    for (const [name, m] of [
      [p.baseline, x.a],
      [p.candidate, x.b],
    ]) {
      if (m)
        lines.push(
          row([
            text(name),
            fmt(m.accuracy, '%'),
            ...(risk
              ? [
                  fmt(m.coverage, '%'),
                  fmt(m.precision, '%'),
                  m.high ? m.missed + '/' + m.high : '缺少样本',
                ]
              : []),
            fmt(m.latency, ' ms', 2),
            fmt(m.cost, ' 元', 3),
          ]),
        );
    }
    lines.push('', '## 候选方案 · ' + x.state, '');
    for (const [k, ok, detail] of x.rules)
      lines.push(
        '- ' + k + '　' + detail + '（' + (ok === null ? '待补' : ok ? '达标' : '未达标') + '）',
      );
    const cols = ['编号', '预期', ...(x.a ? ['基线'] : []), '候选', '原因及处理'];
    lines.push('', '## 错误复盘', '', row(cols), row(cols.map(() => '---')));
    for (const r of p.items.filter(
      (t) => t.expected !== t.b.label || (x.a && t.expected !== t.a.label),
    ))
      lines.push(row([r.id, r.expected, ...(x.a ? [r.a.label] : []), r.b.label, r.note].map(text)));
    lines.push(
      '',
      '## 人工确认',
      '',
      ...CHECKS.map((v, i) => '- [' + (p.checks[i] ? 'x' : ' ') + '] ' + v),
      '',
      '明细输入保留在本地项目文件中。评审建议不触发实际部署。',
    );
    return lines.join('\n') + '\n';
  }
  const logic = { blank, sample, validate, kind, metrics, assess, report, fmt, CHECKS };
  if (typeof module !== 'undefined' && module.exports) module.exports = logic;
  else ctx.Kit = logic;
})(globalThis);
