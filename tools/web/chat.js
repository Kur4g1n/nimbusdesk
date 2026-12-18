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
  el('memory').open = false;
  el('os').value = '';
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

function node(tag, text = '', style = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = style;
  return item;
}

const tools = {
  search_knowledge: 'Поиск по документам',
  get_account: 'Проверка тарифа',
  get_service_status: 'Статус сервиса',
  get_ticket: 'Проверка обращения',
  create_ticket: 'Создание обращения'
};
function step({name, state}) {
  const suffix = {running:'…', denied:' — нет доступа', error:' — ошибка', done:' ✓'};
  return (tools[name] || name) + (suffix[state] || '');
}

function format(target, text) {
  const sources = text.match(/\nМатериалы: (\[[^\n]+\])$/)?.[1];
  const body = sources ? text.slice(0, text.lastIndexOf('\nМатериалы: ')) : text;
  target.replaceChildren();
  for (const [i, part] of body.split(/(```[\s\S]*?```|`[^`\n]+`|\*\*[^*\n]+\*\*)/g).entries()) {
    if (i % 2 === 0) target.append(part);
    else if (part.startsWith('```')) target.append(node('pre', part.slice(3,-3).replace(/^\w*\n/, '').trimEnd()));
    else if (part.startsWith('`') && part.endsWith('`')) target.append(node('code', part.slice(1,-1)));
    else if (part.startsWith('**') && part.endsWith('**')) target.append(node('b', part.slice(2,-2)));
  }
  if (sources) {
    const list = node('div', 'Источники', 'sources');
    for (const source of sources.split(/\]\s+\[/)) list.append(node('code', source.replace(/^\[|\]$/g,'')));
    target.append(list);
  }
}

function draft(target, {id, service_id, subject, description}) {
  const raw = node('details');
  raw.append(node('summary','Данные JSON'), node('pre',JSON.stringify({id, service_id, subject, description},null,2)));
  target.replaceChildren(node('small','Черновик обращения · '+service_id),node('div',subject,'subject'));
  if (description !== subject) target.append(node('div', description));
  target.append(raw);
}

function confirmButton(id) {
  document.querySelector('#history button')?.remove();
  const button = node('button','Подтвердить создание обращения','primary');
  button.onclick = () => {
    if (busy) return;
    button.remove();
    send('Подтверждаю создание обращения', {operation:'confirm_proposal',proposal:id});
  };
  return button;
}

async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  while (true) {
    const {value, done} = await reader.read();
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

el('preferences').onsubmit = event => {
  event.preventDefault();
  const value = el('os').value.trim();
  if (!value || busy) return;
  el('os').value = '';
  send('Запомнить ОС для инструкций · '+value, {operation:'remember',memory_key:'client_os',value});
};
el('forget').onclick = () => send('Удалить ОС из памяти', {operation:'delete_memory',memory_key:'client_os'});

async function send(text, body = {operation:'message',text}) {
  if (busy || !text) return;
  busy = true;
  const controls = document.querySelectorAll('#chat button');
  controls.forEach(x => x.disabled = true);
  const history = el('history');
  const answer = node('article');
  const status = node('div','Обрабатываю запрос…','steps');
  const content = node('div','','content');
  answer.append(status, content);
  history.append(node('article',text,'mine'), answer);
  history.scrollTop = history.scrollHeight;
  let output = '', end, ticket;
  try {
    const res = await request('/chat', {...body, session, idempotency_key:crypto.randomUUID()});
    if (!res.ok) throw Error();
    for await (const [event, data] of events(res)) {
      if (event === 'tool') status.textContent = step(data);
      if (event === 'model') status.textContent = (data.phase === 'plan' ? 'Выбирает инструменты · ' : 'Готовит ответ · ')+data.model+'…';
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
    content.textContent = (output ? output+'\n' : '')+(end?.reason || 'Запрос не завершён. Проверьте подключение или начните новый диалог.');
  } finally {
    status.textContent = (end?.tools || []).map(step).join(' · ');
    const calls = end?.llm || [];
    const model = calls.length ? calls[0].model+' · '+calls.map(c => (c.phase === 'plan' ? 'План' : 'Ответ')+' · '+c.seconds.toFixed(2)+' с').join(', ') : 'Без вызова модели';
    const price = Number.isFinite(end?.usd) ? 'USD '+end.usd.toFixed(8) : 'USD —';
    answer.append(node('small',model+' · '+price.replace(' ', '\u00a0'),'price'));
    history.scrollTop = history.scrollHeight;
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
