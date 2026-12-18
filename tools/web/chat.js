'use strict';
const el = id => document.getElementById(id);
let token, session, busy = false;
function request(path, body) {
  return fetch(path, {method:'POST', headers:{Authorization:'Bearer '+token,
    'Content-Type':'application/json'}, body:JSON.stringify(body), redirect:'error'});
}
function reset() {
  session = crypto.randomUUID();
  el('history').replaceChildren();
  el('question').value = '';
  el('question').focus();
}
el('auth').onsubmit = async event => {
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
function bubble(text, mine=false) {
  const node = document.createElement('article');
  if (mine) node.className = 'mine';
  node.textContent = text;
  el('history').append(node);
  node.scrollIntoView({block:'nearest'});
  return node;
}
async function send(text, proposal) {
  if (busy || !text) return;
  busy = true;
  const controls = document.querySelectorAll('#chat button');
  controls.forEach(x => x.disabled = true);
  bubble(text, true);
  const answer = bubble('Ищу ответ…');
  let output = '', end;
  try {
    const body = proposal ? {operation:'confirm_proposal',proposal} : {operation:'message',text};
    const res = await request('/chat', {...body, session, idempotency_key:crypto.randomUUID()});
    if (!res.ok) throw Error();
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    while (true) {
      const part = await reader.read();
      if (part.done) break;
      buffer += part.value;
      const events = buffer.split('\n\n');
      buffer = events.pop();
      for (const entry of events) {
        const [event, data] = entry.split('\n');
        if (event === 'event: text') {
          output += JSON.parse(data.slice(6));
          answer.textContent = output;
          el('history').scrollTop = el('history').scrollHeight;
        }
        if (event === 'event: end') end = JSON.parse(data.slice(6));
      }
    }
    if (end?.state !== 'done') throw Error();
    if (end.proposal) {
      const button = document.createElement('button');
      button.textContent = 'Подтвердить создание обращения';
      button.onclick = () => {
        if (busy) return;
        button.remove();
        send('Подтверждаю создание обращения',end.proposal);
      };
      answer.append(document.createElement('br'),button);
      button.scrollIntoView({block:'nearest'});
    }
  } catch {
    answer.textContent = (output ? output+'\n' : '')+'Запрос не завершён. Проверьте подключение или начните новый диалог.';
  } finally {
    const amount = document.createElement('small');
    amount.className = 'price';
    amount.textContent = Number.isFinite(end?.usd) ? 'USD '+end.usd.toFixed(8) : 'USD —';
    answer.append(amount);
    el('history').scrollTop = el('history').scrollHeight;
    busy = false;
    controls.forEach(x => x.disabled = false);
    el('question').focus();
  }
}
el('send').onsubmit = event => {
  event.preventDefault();
  if (busy) return;
  const text = el('question').value.trim();
  el('question').value = '';
  send(text);
};
for (const button of el('actions').children) button.onclick = () => send(button.textContent);
