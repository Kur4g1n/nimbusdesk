import assert from 'node:assert/strict';
import test from 'node:test';
import { events } from './public/events.js';
import { metrics, step } from './public/view.js';

test('Preserves split UTF-8 and multiple SSE frames', async () => {
  const bytes = new TextEncoder().encode(
    'event: text\ndata: "Привет"\n\nevent: end\r\ndata: {"state":"done"}\r\n\r\n',
  );
  const response = new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(bytes.slice(0, 20));
        controller.enqueue(bytes.slice(20));
        controller.close();
      },
    }),
  );
  const received = [];
  for await (const event of events(response)) received.push(event);
  assert.deepEqual(received, [
    ['text', 'Привет'],
    ['end', { state: 'done' }],
  ]);
});

test('Distinguishes missing usage from zero cost', () => {
  assert.match(metrics({ usd: 0 }, false), /0\.00000000/);
  assert.match(metrics({}, false), /—$/);
  assert.match(step({ name: 'get_account', state: 'denied' }), /нет доступа/);
});
