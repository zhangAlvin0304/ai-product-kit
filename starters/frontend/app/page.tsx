'use client';
import { useState, useEffect, useRef } from 'react';
import { events } from './contract.mjs';
type Experiment = { id: string; text: string; action: string; measure: string; demo: boolean };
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
  const [items, setItems] = useState<Experiment[]>([]);
  const [login, setLogin] = useState(false),
    [privateMode, setPrivate] = useState(false);
  const [message, setMessage] = useState('正在读取…'),
    [text, setText] = useState(''),
    [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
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
      setItems(data.items);
      setPrivate(data.login);
      setLogin(false);
      setMessage('');
    } catch {
      setMessage('历史加载失败，请检查网络后刷新');
    }
  }
  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, []);
  async function run() {
    setBusy(true);
    const ac = new AbortController();
    abort.current = ac;
    try {
      setMessage('正在提交…');
      const r = await request('stream', { text }, ac.signal);
      if (!r.body) throw Error('未收到响应');
      for await (const { kind, body } of events(r.body)) {
        if (kind === 'progress') setMessage(body.step);
        if (kind === 'error') throw Error(body.detail);
        if (kind === 'done') {
          setItems((prev) => [body, ...prev].slice(0, 30));
          setText('');
          setMessage('已保存');
          return;
        }
      }
      throw Error('连接中断，请刷新后检查记录');
    } catch (e) {
      setMessage(
        ac.signal.aborted
          ? '已停止接收，服务可能仍在处理，请刷新确认'
          : e instanceof Error
            ? e.message
            : '请求失败',
      );
    } finally {
      setBusy(false);
    }
  }
  async function access() {
    setBusy(true);
    try {
      await request(login ? 'login' : 'logout', login ? { code } : {});
      setCode('');
      setItems([]);
      setText('');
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
        <strong>FIELD NOTES &nbsp; / &nbsp; 验证笔记</strong>
        {privateMode && !login && (
          <button disabled={busy} onClick={access}>
            退出
          </button>
        )}
      </header>
      <h1 className="mt-12 mb-6 text-3xl font-bold">把用户反馈变成一次实验</h1>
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
            <label htmlFor="feedback">用户遇到了什么问题？</label>
            <textarea
              id="feedback"
              rows={4}
              placeholder="例如，完成编辑后找不到导出入口"
              maxLength={2000}
              disabled={busy}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <div className="flex items-center justify-between">
              <small>{text.length} / 2000</small>
              {busy ? (
                <button type="button" onClick={() => abort.current?.abort()}>
                  停止接收
                </button>
              ) : (
                <button disabled={!text.trim()}>生成实验</button>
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
            <h2 className="font-bold">最近的实验</h2>
            <button disabled={busy} onClick={load}>
              刷新
            </button>
          </div>
          {items.length === 0 && !message && <p>生成后可在这里回看最近 30 条记录。</p>}
          {items.map((r) => (
            <article key={r.id}>
              <small>{r.demo ? '离线演示 · 固定样例' : '模型生成 · 需复核'}</small>
              <h3 className="my-3 font-semibold">{r.text}</h3>
              <p>行动建议　{r.action}</p>
              <p>验证方法　{r.measure}</p>
            </article>
          ))}
        </section>
      )}
    </main>
  );
}
