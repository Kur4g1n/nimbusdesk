export async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const entries = buffer.split(/\r?\n\r?\n/);
    buffer = entries.pop();
    for (const entry of entries) {
      const [event, data] = entry.split(/\r?\n/);
      if (event.startsWith('event: ') && data?.startsWith('data: ')) {
        yield [event.slice(7), JSON.parse(data.slice(6))];
      }
    }
  }
}
