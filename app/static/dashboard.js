(() => {
  const root = document.documentElement;
  const storageKey = 'company-agent-dashboard-settings';
  const themeKey = 'company-agent-theme';
  const titles = { overview: 'نظرة عامة', conversations: 'المحادثات', data: 'البيانات', integrations: 'التكاملات', 'api-settings': 'إعدادات API' };
  const toast = (message) => { const el = document.getElementById('toast'); el.textContent = message; el.classList.add('show'); setTimeout(() => el.classList.remove('show'), 2400); };
  const setTheme = (theme) => { root.dataset.theme = theme; localStorage.setItem(themeKey, theme); document.getElementById('theme-toggle').textContent = theme === 'dark' ? '☀' : '☾'; };
  setTheme(localStorage.getItem(themeKey) || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  document.getElementById('theme-toggle').addEventListener('click', () => setTheme(root.dataset.theme === 'dark' ? 'light' : 'dark'));
  const showView = (name) => {
    document.querySelectorAll('.view').forEach(view => view.classList.toggle('active', view.id === `view-${name}`));
    document.querySelectorAll('.nav-item').forEach(item => item.classList.toggle('active', item.dataset.view === name));
    document.getElementById('page-title').textContent = titles[name] || titles.overview;
    document.getElementById('sidebar').classList.remove('open');
    if (location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
  };
  document.querySelectorAll('[data-view], [data-view-link]').forEach(item => item.addEventListener('click', () => showView(item.dataset.view || item.dataset.viewLink)));
  document.getElementById('mobile-menu').addEventListener('click', () => document.getElementById('sidebar').classList.toggle('open'));
  showView((location.hash || '#overview').slice(1) in titles ? (location.hash || '#overview').slice(1) : 'overview');

  const updateSummary = async () => {
    try {
      const response = await fetch('/api/dashboard/summary', { headers: { Accept: 'application/json' } });
      if (!response.ok) throw new Error('summary unavailable');
      const data = await response.json();
      document.getElementById('metric-messages').textContent = Number(data.messages || 0).toLocaleString('ar-EG');
      document.getElementById('metric-customers').textContent = Number(data.customers || 0).toLocaleString('ar-EG');
      document.getElementById('metric-orders').textContent = Number(data.orders || 0).toLocaleString('ar-EG');
      document.getElementById('metric-tickets').textContent = Number(data.tickets || 0).toLocaleString('ar-EG');
    } catch (error) {
      ['metric-messages','metric-customers','metric-orders','metric-tickets'].forEach(id => { document.getElementById(id).textContent = '—'; });
    }
  };
  updateSummary();
  document.getElementById('refresh-btn').addEventListener('click', () => { updateSummary(); toast('تم تحديث بيانات اللوحة'); });

  const forms = ['api-form', 'telegram-form', 'ai-form'];
  const fields = forms.flatMap(id => [...document.querySelectorAll(`#${id} input, #${id} select`)]);
  const loadSettings = () => { try { const values = JSON.parse(localStorage.getItem(storageKey) || '{}'); fields.forEach(field => { if (values[field.name] !== undefined) field.value = values[field.name]; }); } catch (_) {} };
  loadSettings();
  document.getElementById('save-settings').addEventListener('click', (event) => { event.preventDefault(); const values = {}; fields.forEach(field => { if (field.value) values[field.name] = field.value; }); localStorage.setItem(storageKey, JSON.stringify(values)); document.getElementById('settings-status').textContent = 'تم الحفظ في هذا المتصفح فقط'; toast('تم حفظ إعدادات المعاينة محليًا'); });
  document.getElementById('clear-settings').addEventListener('click', (event) => { event.preventDefault(); localStorage.removeItem(storageKey); fields.forEach(field => { if (field.type === 'password') field.value = ''; }); document.getElementById('settings-status').textContent = 'تم مسح القيم المحلية'; toast('تم مسح الإعدادات من المتصفح'); });
})();
