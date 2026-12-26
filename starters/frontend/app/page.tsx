'use client';
import { useState, useEffect, useRef, useEffectEvent } from 'react';

import product from './product.json';

type Control = {
  type: string;
  title: string;
  description?: string;
  control?: string;
  format?: string;
  minLength?: number;
  maxLength?: number;
  minimum?: number;
  maximum?: number;
  enum?: string[];
};
type Contract = { fields: Record<string, Control>; required: string[] };
function display(v: unknown) {
  return v == null ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);
}
type SavedItem = {
  [key: string]: unknown;
  id: string;
  text: string;
  demo: boolean;
  review_hint?: string;
};
async function request(path: string, body?: object, signal?: AbortSignal) {
  const r = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
    signal,
    cache: 'no-store',
  });
  if (!r.ok) throw Error((await r.json()).detail || '请求未完成');
  return r;
}
export default function Page() {
  const [items, setItems] = useState<SavedItem[]>([]);
  const [login, setLogin] = useState(false),
    [privateMode, setPrivate] = useState(false);
  const [message, setMessage] = useState('正在读取…'),
    [values, setValues] = useState<Record<string, string>>({}),
    [schema, setSchema] = useState<Contract>({ fields: {}, required: [] }),
    [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef('');
  const [job, setJob] = useState('');
  async function load() {
    try {
      const r = await fetch('/api/history', { cache: 'no-store' });
      if (r.status === 401) {
        setItems([]);
        setLogin(true);
        setMessage('请输入个人邀请码');
        return;
      }
      if (!r.ok) throw Error();
      const data = await r.json();
      const contract = await (await request('contract')).json();
      setSchema(contract);
      setItems(data.items);
      setPrivate(data.login);
      setLogin(false);
      setMessage('');
      const last = sessionStorage.getItem('pending');
      if (last && /^[0-9a-f]{32}$/.test(last)) void watch(last);
    } catch {
      setMessage('历史加载失败，请检查网络后刷新');
    }
  }
  const initialLoad = useEffectEvent(load);
  useEffect(() => {
    const timer = setTimeout(() => void initialLoad(), 0);
    return () => clearTimeout(timer);
  }, []);

  async function watch(id: string) {
    active.current = id;
    setBusy(true);
    setJob(id);
    sessionStorage.setItem('pending', id);
    try {
      for (;;) {
        const r = await fetch('/api/jobs/' + id, { cache: 'no-store' });
        if (r.status === 404) sessionStorage.removeItem('pending');
        if (!r.ok) throw Error('无法读取任务，请检查登录状态后刷新');
        const data = await r.json();
        if (data.state === 'done') {
          setItems((prev) =>
            [data.result, ...prev.filter((x) => x.id !== data.result.id)].slice(0, 30),
          );
          setValues({});
          setMessage('已保存');
          break;
        }
        if (['cancelled', 'interrupted', 'failed'].includes(data.state)) {
          if (Object.keys(schema.fields).join() === 'text') setValues({ text: data.text || '' });
          else if (data.text)
            setValues(
              Object.fromEntries(
                Object.entries(JSON.parse(data.text)).map(([key, v]) => [key, String(v)]),
              ),
            );
          setMessage(
            data.state === 'cancelled'
              ? '任务已取消，已发送的调用可能产生费用'
              : '处理失败或服务重启，请核对历史后手动重试',
          );
          break;
        }
        setMessage(data.state === 'queued' ? '排队中…' : '正在处理，可刷新后继续查看');
        await new Promise((resolve) => setTimeout(resolve, 400));
      }
      sessionStorage.removeItem('pending');
    } catch (e) {
      setMessage(e instanceof Error ? e.message : '连接中断，请刷新续接任务');
    } finally {
      active.current = '';
      setBusy(false);
      setJob('');
    }
  }
  async function cancel() {
    if (active.current)
      try {
        await request('jobs/' + active.current + '/cancel', {});
      } catch {
        setMessage('取消未确认，请刷新核实任务状态');
      }
  }
  async function run() {
    setBusy(true);
    setMessage('正在提交…');
    try {
      const inputs = Object.fromEntries(
        Object.entries(schema.fields)
          .filter(([key]) => values[key]?.trim())
          .map(([key, f]) => [
            key,
            ['integer', 'number'].includes(f.type) ? Number(values[key]) : values[key].trim(),
          ]),
      );
      const text = JSON.stringify(inputs);
      const digest = Array.from(
        new Uint8Array(
          await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text.trim())),
        ),
      ).join('-');
      const prev = sessionStorage.getItem('request')?.split('/');
      const request_id = prev?.[0] === digest ? prev[1] : crypto.randomUUID().replaceAll('-', '');
      sessionStorage.setItem('request', digest + '/' + request_id);
      const response = await request('jobs', { inputs, request_id });
      const data = await response.json();
      sessionStorage.removeItem('request');
      await watch(data.id);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : '请求失败，请用相同输入重试');
      setBusy(false);
    }
  }
  async function access() {
    setBusy(true);
    try {
      await request(login ? 'login' : 'logout', login ? { code } : {});
      sessionStorage.removeItem('pending');
      sessionStorage.removeItem('request');
      setCode('');
      setItems([]);
      setValues({});
      await load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : '操作失败');
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="mx-auto max-w-3xl px-5 py-10">
      <header className="flex items-center justify-between">
        <strong>{privateMode ? '受邀访问' : '工作区'}</strong>
        {privateMode && !login && (
          <button disabled={busy} onClick={access}>
            退出
          </button>
        )}
      </header>
      <h1 className="mt-12 mb-6 text-3xl font-bold">{product.title}</h1>
      {login ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void access();
          }}
        >
          <input
            aria-label="邀请码"
            type="password"
            autoComplete="off"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <button disabled={busy || !code}>登录</button>
        </form>
      ) : (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void run();
            }}
          >
            {Object.entries(schema.fields).map(([key, f]) => {
              const id = key === 'text' ? 'task' : 'field-' + key;
              const props = {
                id,
                name: key,
                required: schema.required.includes(key),
                disabled: busy,
                value: values[key] ?? '',
                placeholder: f.description,
                onChange: (
                  e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>,
                ) => setValues((prev) => ({ ...prev, [key]: e.target.value })),
              };
              return (
                <div key={key}>
                  <label htmlFor={id}>{f.title}</label>
                  {f.enum ? (
                    <select {...props}>
                      <option value="">请选择</option>
                      {f.enum.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : f.control === 'textarea' ? (
                    <textarea {...props} rows={4} minLength={f.minLength} maxLength={f.maxLength} />
                  ) : (
                    <input
                      {...props}
                      type={
                        f.format === 'uri' || f.control === 'url'
                          ? 'url'
                          : ['integer', 'number'].includes(f.type)
                            ? 'number'
                            : 'text'
                      }
                      step={f.type === 'integer' ? 1 : 'any'}
                      min={f.minimum}
                      max={f.maximum}
                      minLength={f.minLength}
                      maxLength={f.maxLength}
                    />
                  )}
                </div>
              );
            })}
            <div className="flex items-center justify-between">
              <small>
                {schema.fields.text?.maxLength
                  ? (values.text || '').length + ' / ' + schema.fields.text.maxLength
                  : ''}
              </small>
              {busy ? (
                <button type="button" disabled={!job} onClick={cancel}>
                  取消任务
                </button>
              ) : (
                <button
                  disabled={
                    !Object.keys(schema.fields).length ||
                    schema.required.some((key) => !values[key]?.trim())
                  }
                >
                  {product.button}
                </button>
              )}
            </div>
          </form>
        </>
      )}
      <p role="status" className="my-3 min-h-6">
        {message}
      </p>
      {!login && (
        <section>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-bold">{product.history}</h2>
            <button disabled={busy} onClick={load}>
              刷新
            </button>
          </div>
          {items.length === 0 && !message && <p>提交后可在这里回看最近 30 条记录。</p>}
          {items.map((r) => (
            <article key={r.id}>
              <small>{r.demo ? '离线演示 · 固定样例' : '模型生成 · 需复核'}</small>
              <h3 className="my-3 font-semibold">{r.text}</h3>
              {Object.entries(product.fields).map(([key, title]) => (
                <p key={key}>
                  {title}　{display(r[key])}
                </p>
              ))}
              {r.review_hint && <p className="mt-2 font-semibold">{r.review_hint}</p>}
            </article>
          ))}
        </section>
      )}
    </main>
  );
}
