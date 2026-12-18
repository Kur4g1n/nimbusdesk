export function node(tag, text = '', style = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = style;
  return item;
}

const tools = {
  get_questions: 'Мои прошлые вопросы',
  search_knowledge: 'Поиск по документам',
  get_account: 'Проверка тарифа',
  get_service_status: 'Статус сервиса',
  get_ticket: 'Проверка обращения',
  create_ticket: 'Создание обращения',
};
export function step({ name, state, retry }) {
  const suffix = { running: '…', denied: ' — нет доступа', error: ' — ошибка', done: ' ✓' };
  return (tools[name] || name) + (suffix[state] || '') + (retry ? ` · повторов: ${retry}` : '');
}

export function format(target, text) {
  const sources = text.match(/\nМатериалы: (\[[^\n]+\])$/)?.[1];
  const body = sources ? text.slice(0, text.lastIndexOf('\nМатериалы: ')) : text;
  target.replaceChildren();
  for (const [i, part] of body.split(/(```[\s\S]*?```|`[^`\n]+`|\*\*[^*\n]+\*\*)/g).entries()) {
    if (i % 2 === 0) target.append(part);
    else if (part.startsWith('```'))
      target.append(
        node(
          'pre',
          part
            .slice(3, -3)
            .replace(/^\w*\n/, '')
            .trimEnd(),
        ),
      );
    else if (part.startsWith('`') && part.endsWith('`'))
      target.append(node('code', part.slice(1, -1)));
    else if (part.startsWith('**') && part.endsWith('**'))
      target.append(node('b', part.slice(2, -2)));
  }
  if (sources) {
    const list = node('div', 'Источники', 'sources');
    for (const source of sources.split(/\]\s+\[/))
      list.append(node('code', source.replace(/^\[|\]$/g, '')));
    target.append(list);
  }
}

export function draft(target, { id, service_id, subject, description }) {
  const raw = node('details');
  raw.append(
    node('summary', 'Данные JSON'),
    node('pre', JSON.stringify({ id, service_id, subject, description }, null, 2)),
  );
  target.replaceChildren(
    node('small', `Черновик обращения · ${service_id}`),
    node('div', subject, 'subject'),
  );
  if (description !== subject) target.append(node('div', description));
  target.append(raw);
}

export function metrics(end, simulated) {
  const phases = { memory: 'Память', plan: 'План', answer: 'Ответ' };
  const calls = end?.llm || [];
  let model = simulated ? 'Имитатор LLM' : 'Без вызова модели';
  if (calls.length) {
    const durations = calls.map((c) => `${phases[c.phase]} · ${c.seconds.toFixed(2)} с`);
    model = `${calls[0].model} · ${durations.join(', ')}`;
  }
  const price = Number.isFinite(end?.usd) ? end.usd.toFixed(8) : '—';
  return `${model} · USD\u00a0${price}`;
}
