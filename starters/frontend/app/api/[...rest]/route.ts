import { NextRequest } from 'next/server';
import { allowed } from '../../contract.mjs';
import { isIP } from 'node:net';

type Context = { params: Promise<{ rest: string[] }> };
async function proxy(req: NextRequest, ctx: Context) {
  const path = (await ctx.params).rest.join('/');
  const deny = (status: number) =>
    Response.json({ detail: '请求未完成，请核对服务和输入' }, { status });
  if (!allowed(req.method, path, process.env.EXTRA_APIS)) return deny(404);
  const host = req.headers.get('host') || '';
  const loopback = /^(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?$/.test(host);
  const origin =
    process.env.PUBLIC_ORIGIN ||
    (loopback ? req.nextUrl.protocol + '//' + host : req.nextUrl.origin);
  const backend = process.env.BACKEND_URL || 'http://127.0.0.1:8000';
  if (!/^https?:\/\/[^/?#@]+$/.test(backend)) return deny(503);
  const headers = new Headers({ 'content-type': 'application/json' });
  const session = req.cookies.get('pilot_sid')?.value;
  if (session && /^[0-9a-f.]+$/.test(session)) headers.set('cookie', 'pilot_sid=' + session);
  if (process.env.PROXY_SECRET) headers.set('x-proxy-key', process.env.PROXY_SECRET);
  const field = process.env.TRUSTED_IP_HEADER;
  const ip = field && req.headers.get(field)?.trim();
  if (ip && isIP(ip)) headers.set('x-pilot-client', ip);
  let body: string | undefined;
  if (req.method === 'POST') {
    if (
      req.headers.get('origin') !== origin ||
      req.headers.get('content-type')?.split(';')[0] !== 'application/json'
    )
      return deny(403);
    if (!req.body || Number(req.headers.get('content-length')) > 16384) return deny(413);
    const reader = req.body.getReader();
    const decoder = new TextDecoder();
    body = '';
    let size = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 16384) {
        await reader.cancel();
        return deny(413);
      }
      body += decoder.decode(value, { stream: true });
    }
    body += decoder.decode();
  }
  try {
    const response = await fetch(backend + '/api/' + path, {
      method: req.method,
      headers,
      body,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.any([req.signal, AbortSignal.timeout(105000)]),
    });
    const outgoing = new Headers({
      'cache-control': 'no-store',
      'x-accel-buffering': 'no',
      'content-type': response.headers.get('content-type') || 'application/json',
    });
    for (const cookie of response.headers.getSetCookie())
      if (cookie.startsWith('pilot_sid=')) outgoing.append('set-cookie', cookie);
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return deny(502);
  }
}
export { proxy as GET, proxy as POST };
