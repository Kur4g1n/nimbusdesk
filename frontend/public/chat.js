import { events } from './events.js';
import { draft, format, metrics, node, step } from './view.js';
const el = (id) => document.getElementById(id);
let token;
let session;
let busy = false;
function request(path, body) {
  return fetch(path, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    redirect: 'error',
  });
}
function reset() {
  session = crypto.randomUUID();
  el('history').replaceChildren();
  el('question').value = '';
  el('question').focus();
}
el('auth').onsubmit = async (event) => {
  event.preventDefault();
  token = el('password').value.trim();
  el('password').value = '';
  el('notice').textContent = 'Проверяем пароль…';
  try {
    const res = await request('/session', {});
    if (!res.ok) throw Error();
    el('name').textContent = (await res.json()).user;
    el('chat').hidden = el('account').hidden = false;
    el('login').hidden = true;
    reset();
  } catch {
    token = '';
    el('notice').textContent = 'Войти не удалось. Проверьте пароль и подключение.';
  }
};
el('logout').onclick = () => location.reload();
el('reset').onclick = reset;

function confirmButton(id) {
  document.querySelector('#history button')?.remove();
  const button = node('button', 'Подтвердить создание обращения', 'primary');
  button.onclick = () => {
    if (busy) return;
    button.remove();
    send('Подтверждаю создание обращения', { operation: 'confirm_proposal', proposal: id });
  };
  return button;
}

async function send(text, body = { operation: 'message', text }) {
  if (busy || !text) return;
  busy = true;
  const controls = document.querySelectorAll('#chat button');
  for (const control of controls) control.disabled = true;
  const history = el('history');
  const answer = node('article');
  const status = node('div', 'Обрабатываю запрос…', 'steps');
  const content = node('div', '', 'content');
  answer.append(status, content);
  history.append(node('article', text, 'mine'), answer);
  history.scrollTop = history.scrollHeight;
  let output = '';
  let end;
  let ticket;
  let simulated = false;
  try {
    const res = await request('/chat', { ...body, session, idempotency_key: crypto.randomUUID() });
    if (!res.ok) throw Error();
    for await (const [event, data] of events(res)) {
      if (event === 'tool') status.textContent = step(data);
      if (event === 'model') {
        simulated = data.model === 'Имитатор LLM';
        status.textContent = `${
          (data.phase === 'plan' ? 'Выбирает инструменты · ' : 'Готовит ответ · ') + data.model
        }…`;
      }
      if (event === 'proposal') ticket = data;
      if (event === 'text' && !ticket) {
        output += data;
        content.textContent = output;
      }
      if (event === 'end') end = data;
      history.scrollTop = history.scrollHeight;
    }
    if (end?.state !== 'done') throw Error();
    if (ticket) draft(content, ticket);
    else format(content, output);
    if (end.proposal) content.append(confirmButton(end.proposal));
  } catch {
    content.textContent =
      (output ? `${output}\n` : '') +
      (end?.reason || 'Запрос не завершён. Проверьте подключение или начните новый диалог.');
  } finally {
    status.textContent = (end?.tools || []).map(step).join(' · ');
    answer.append(node('small', metrics(end, simulated), 'price'));
    history.scrollTop = history.scrollHeight;
    busy = false;
    for (const control of controls) control.disabled = false;
    el('question').focus();
  }
}
el('send').onsubmit = (event) => {
  event.preventDefault();
  if (busy) return;
  const text = el('question').value.trim();
  el('question').value = '';
  send(text);
};
for (const button of el('actions').children) button.onclick = () => send(button.textContent);
