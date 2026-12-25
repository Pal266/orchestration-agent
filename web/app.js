const el = id => document.getElementById(id);
const names = {codex:'Codex CLI', claude:'Claude Code'};
const statuses = {offline:'Процес не знайдено', observed:'Є записи в журналі',
  free:'Вільна', busy:'Зайнята', unknown:'Невідомо', active:'Запущено'};
const clock = n => new Date(n*1000).toLocaleTimeString('uk-UA');
const count = n => n == null ? '—' : n.toLocaleString('uk-UA');
function node(tag, value, cls) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  for (const child of [value].flat()) item.append(child);
  return item;
}
const pill = s => node('span',statuses[s],'pill '+s);
const small = s => node('small',s);
let data, permissions = false;
function card([id, info]) {
  const list = data.rows.filter(r=>r.provider===id);
  const metrics = [['Виявлено моделей',list.filter(r=>r.model!=='Модель ще невідома').length],
    ['Зайнято',list.filter(r=>r.status==='busy').length],
    ['Процесів',info.pids?.length]];
  const title = node('strong',[node('b',id==='codex'?'›_':'✳',id),names[id]]);
  return node('div',[
    node('div',[title,pill(info.status)],'line'),
    node('div',metrics.map(([key,n])=>node('div',[node('b',count(n)),small(key)])),'metrics'),
    small(info.pids?.length?'PID · '+info.pids.join(', '):'PID недоступний')
  ],'card');
}
function row(values) {
  return node('tr',values.map(v=>node('td',v)));
}
function render() {
  if (!data) return;
  el('live').textContent = '●  Локально   ·   '+clock(data.now);
  el('warning').textContent = [data.demo?'Демонстрація · Усі показники змодельовано':'',
    data.invalid?'Проблеми читання файлів — '+data.invalid:''].filter(Boolean).join(' · ');
  el('cards').replaceChildren(...Object.entries(data.catalogs).map(card));
  const headings = permissions ? ['Агент','Джерело','Правило','Значення'] :
    ['Модель','Агент','Стан','Сеанс','Токени'];
  el('head').replaceChildren(node('tr', headings.map(h=>node('th',h))));
  const q = el('search').value.toLowerCase().trim();
  const provider = el('provider').value, status = el('status').value;
  const matches = (id, value) => (!provider || provider===id) && value.toLowerCase().includes(q);
  const rows = [];
  if (permissions) {
    for (const a of data.agents) {
      const rules = a.permissions.length?a.permissions:[['—','—','Правил не виявлено']];
      for (const [file,kind,value] of rules) {
        if (matches(a.provider,[names[a.provider],file,kind,value].join(' ')))
          rows.push(row([names[a.provider],file,node('b',kind),node('div',value,'grant')]));
      }
    }
  } else {
    for (const m of data.rows) {
      if (status && m.status!==status) continue;
      for (const t of m.tasks.length?m.tasks:[null]) {
        if (!matches(m.provider,m.model+' '+names[m.provider])) continue;
        rows.push(row([[node('b',m.model),small(m.source)],
          names[m.provider],pill(m.status),t?.id??'—',count(t?.tokens)]));
      }
    }
  }
  el('body').replaceChildren(...rows);
  el('empty').textContent = rows.length?'':q||provider||(!permissions&&status)?'Збігів немає':
    permissions?'Немає даних.':'Запустіть локальний CLI та відкрийте сеанс, щоб побачити моделі.';
  el('note').textContent = permissions?'Локальні правила з файлів налаштувань. Разові дозволи, політики організації та перевизначення під час запуску можуть змінювати фактичний доступ.':
    'Джерело моделі вказано під її назвою. Активність визначається за журналом, після 5 хв без записів стан невідомий. Токени поточного завдання оновлюються за наявності даних. PID належить процесу CLI, зв’язок із сеансом невідомий.';
}
for (const id of ['models','permissions']) el(id).onclick = ()=>{
  permissions = id==='permissions';
  el('status').hidden = permissions;
  el('search').value = '';
  el('search').placeholder = permissions?'Пошук правила':'Пошук моделі або агента';
  for (const tab of ['models','permissions']) el(tab).setAttribute('aria-pressed',String(tab===id));
  render();
};
for (const id of ['provider','search','status']) el(id).oninput = render;
async function refresh(){
  try {
    const response = await fetch('/state',{signal:AbortSignal.timeout(3000)});
    data = await response.json();
    render();
  } catch {
    data = null;
    el('live').textContent = 'Немає зв’язку';
    for (const id of ['cards','body','empty']) el(id).replaceChildren();
    el('warning').textContent = 'Локальний монітор недоступний. Повторюємо підключення…';
  }
  setTimeout(refresh,1000);
}
refresh();
