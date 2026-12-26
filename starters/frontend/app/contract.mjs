export function allowed(method, path, extra = '') {
  return method === 'GET'
    ? path === 'contract' ||
        path === 'me' ||
        /^jobs\/[0-9a-f]{32}$/.test(path) ||
        /^history(\/[0-9a-f]{32})?$/.test(path)
    : method === 'POST' &&
        (/^jobs\/[0-9a-f]{32}\/cancel$/.test(path) ||
          ['jobs', 'login', 'logout'].includes(path) ||
          (['generate', 'stream'].includes(path) && extra.split(',').includes(path)));
}
export async function* events(stream) {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      if (buffer.length > 100000) throw Error('响应过长');
      buffer = buffer.replaceAll('\r\n', '\n');
      const chunks = buffer.split('\n\n');
      buffer = chunks.pop();
      for (const item of chunks) {
        const lines = item.split('\n');
        const kind = lines
          .find((s) => s.startsWith('event:'))
          ?.slice(6)
          .trim();
        const data = lines
          .filter((s) => s.startsWith('data:'))
          .map((s) => s.slice(5))
          .join('\n');
        if (kind && data) yield { kind, body: JSON.parse(data) };
      }
    }
  } finally {
    await reader.cancel();
  }
}
