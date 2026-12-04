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
    if (!titles[name]) name = 'overview';
    document.querySelectorAll('.view').forEach(view => view.classList.toggle('active', view.id === `view-${name}`));
    document.querySelectorAll('.nav-item').forEach(item => item.classList.toggle('active', item.dataset.view === name));
    document.getElementById('page-title').textContent = titles[name];
    document.getElementById('sidebar').classList.remove('open');
    if (location.hash !== `#${name}`) history.replaceState(null, '', `#${name}`);
    if (name === 'conversations') loadMessages();
    if (name === 'data') { loadProducts(); loadPolicies(); }
  };
  document.querySelectorAll('[data-view], [data-view-link]').forEach(item => item.addEventListener('click', () => showView(item.dataset.view || item.dataset.viewLink)));
  document.getElementById('mobile-menu').addEventListener('click', () => document.getElementById('sidebar').classList.toggle('open'));
  setTimeout(() => showView((location.hash || '#overview').slice(1)), 0);

  const setChannelStatus = (id, enabled, label = 'غير مفعّل') => { const el = document.getElementById(id); if (!el) return; el.textContent = enabled ? 'متصل' : label; el.className = `channel-status ${enabled ? 'connected' : 'pending'}`; };
  const updateSummary = async () => {
    try {
      const [summaryResponse, statusResponse, dataStatusResponse] = await Promise.all([fetch('/api/dashboard/summary'), fetch('/api/dashboard/settings-status'), fetch('/api/dashboard/data-status')]);
      if (!summaryResponse.ok || !statusResponse.ok || !dataStatusResponse.ok) throw new Error('dashboard unavailable');
      const data = await summaryResponse.json();
      const status = await statusResponse.json();
      const dataStatus = await dataStatusResponse.json();
      document.getElementById('metric-messages').textContent = Number(data.messages || 0).toLocaleString('ar-EG');
      document.getElementById('metric-customers').textContent = Number(data.customers || 0).toLocaleString('ar-EG');
      document.getElementById('metric-orders').textContent = Number(data.orders || 0).toLocaleString('ar-EG');
      document.getElementById('metric-tickets').textContent = Number(data.tickets || 0).toLocaleString('ar-EG');
      const navCount = document.getElementById('nav-message-count');
      if (navCount) navCount.textContent = Number(data.messages || 0).toLocaleString('ar-EG');
      setChannelStatus('status-whatsapp', status.whatsapp);
      setChannelStatus('status-telegram', status.telegram);
      setChannelStatus('status-ollama', status.ollama, 'غير معروف');
      setChannelStatus('status-external-api', status.external_api, 'غير مفعّل');
      const source = document.getElementById('source-company-status');
      if (source) { const records = Number(dataStatus.company_file.records || 0); source.textContent = records ? `${records} سجل` : 'غير متصل'; source.className = `channel-status ${records ? 'connected' : 'pending'}`; }
      const jsonSource = document.getElementById('source-json-status');
      if (jsonSource) { jsonSource.textContent = dataStatus.json_api.configured ? 'جاهز للمزامنة' : 'غير مفعّل'; jsonSource.className = `channel-status ${dataStatus.json_api.configured ? 'connected' : 'pending'}`; }
      const activity = document.getElementById('activity-summary');
      if (activity) activity.innerHTML = `<div class="live-stat"><strong>${Number(data.messages || 0).toLocaleString('ar-EG')}</strong><span>رسالة مسجلة في قاعدة البيانات</span></div><div class="live-stat"><strong>${Number(data.customers || 0).toLocaleString('ar-EG')}</strong><span>عميلًا نشطًا</span></div>`;
    } catch (_) {
      ['metric-messages','metric-customers','metric-orders','metric-tickets'].forEach(id => { document.getElementById(id).textContent = '—'; });
    }
  };
  const esc = (value) => String(value ?? '').replace(/[&<>'"]/g, char => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', "'":'&#39;', '"':'&quot;' }[char]));
  const loadMessages = async () => {
    const body = document.getElementById('messages-body');
    if (!body) return;
    try {
      const response = await fetch('/api/dashboard/messages');
      const rows = (await response.json()).messages || [];
      body.innerHTML = rows.length ? rows.map(row => `<tr><td><span class="table-pill active">${row.message_id.startsWith('telegram:') ? 'Telegram' : 'WhatsApp'}</span></td><td>${esc(row.phone)}</td><td class="message-cell">${esc(row.text)}</td><td>${row.role === 'user' ? 'عميل' : 'الوكيل'}</td><td dir="ltr">${esc(row.created_at)}</td></tr>`).join('') : '<tr><td colspan="5" class="muted">لا توجد رسائل مسجلة حتى الآن.</td></tr>';
    } catch (_) { body.innerHTML = '<tr><td colspan="5" class="muted">تعذر تحميل الرسائل.</td></tr>'; }
  };
  const loadProducts = async () => {
    const body = document.getElementById('products-body');
    if (!body) return;
    try {
      const response = await fetch('/api/dashboard/products');
      const rows = (await response.json()).products || [];
      body.innerHTML = rows.length ? rows.map(row => `<tr><td>${esc(row['Product Name'] || row.name || row.title)}</td><td>${esc(row.Category || row.category || '—')}</td><td>${esc(row.Price ?? row.price ?? '—')}</td><td>${esc(row.Stock ?? row.stock ?? '—')}</td><td><span class="table-pill active">متاح</span></td><td>${row.id ? `<button class="danger-btn delete-product" data-id="${esc(row.id)}">حذف</button>` : '—'}</td></tr>`).join('') : '<tr><td colspan="6" class="muted">لم يتم تحميل منتجات في CustomerAgent.</td></tr>';
      body.querySelectorAll('.delete-product').forEach(button => button.addEventListener('click', async () => {
        if (!window.confirm('هل تريد حذف هذا المنتج نهائيًا؟')) return;
        const response = await fetch(`/api/dashboard/products/${button.dataset.id}`, { method: 'DELETE' });
        const result = await response.json();
        if (!response.ok) { toast(result.error || 'تعذر حذف المنتج'); return; }
        await loadProducts(); updateSummary(); toast('تم حذف المنتج');
      }));
    } catch (_) { body.innerHTML = '<tr><td colspan="5" class="muted">تعذر تحميل المنتجات.</td></tr>'; }
  };
  const productForm = document.getElementById('product-form');
  const loadPolicies = async () => {
    const list = document.getElementById('policies-list');
    if (!list) return;
    try {
      const response = await fetch('/api/dashboard/policies');
      const policies = (await response.json()).policies || [];
      list.innerHTML = policies.length ? policies.map(policy => `<div class="policy-item"><strong>${esc(policy.title)}</strong><span>${esc(policy.category || 'عام')}</span><p>${esc(policy.content)}</p></div>`).join('') : '<p class="muted">لا توجد بيانات سياسات مرفوعة بعد.</p>';
    } catch (_) { list.innerHTML = '<p class="muted">تعذر تحميل بيانات السياسات.</p>'; }
  };
  const loadPolicyTrainingStatus = async () => {
    const status = document.getElementById('policy-training-status');
    if (!status) return;
    try {
      const result = await (await fetch('/api/dashboard/policies/training-status')).json();
      status.textContent = result.status === 'completed' ? `اكتمل التدريب على ${result.records} سجل` : result.status === 'failed' ? 'فشل التدريب' : result.status === 'not_started' ? 'لم يبدأ التدريب' : result.status;
      status.className = `training-status ${result.status === 'completed' ? 'completed' : 'pending'}`;
    } catch (_) { status.textContent = 'تعذر فحص حالة التدريب'; status.className = 'training-status pending'; }
  };
  if (productForm) productForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = document.getElementById('product-form-status');
    const values = Object.fromEntries(new FormData(productForm).entries());
    try {
      const response = await fetch('/api/dashboard/products', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر الحفظ');
      productForm.reset();
      status.textContent = 'تم حفظ المنتج في SQLite وأصبح متاحًا للوكيل';
      await loadProducts();
      toast('تمت إضافة المنتج');
    } catch (error) { status.textContent = `تعذر الحفظ: ${error.message}`; }
  });
  const bulkDataForm = document.getElementById('bulk-data-form');
  if (bulkDataForm) bulkDataForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = document.getElementById('bulk-data-status');
    try {
      const records = JSON.parse(new FormData(bulkDataForm).get('records') || '[]');
      const response = await fetch('/api/dashboard/products/import', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(records) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر الاستيراد');
      status.textContent = `تم استيراد ${result.imported} سجل ورفض ${result.rejected}`;
      bulkDataForm.reset(); await loadProducts(); updateSummary(); toast('تمت إضافة البيانات');
    } catch (error) { status.textContent = `تعذر الاستيراد: ${error.message}`; }
  });
  const fileDataForm = document.getElementById('file-data-form');
  if (fileDataForm) fileDataForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = document.getElementById('file-data-status');
    const fileInput = document.getElementById('data-file');
    if (!fileInput.files.length) { status.textContent = 'اختر ملفًا أولًا'; return; }
    try {
      const response = await fetch('/api/dashboard/products/import-file', { method: 'POST', body: new FormData(fileDataForm) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر رفع الملف');
      status.textContent = `تم استيراد ${result.imported} سجل ورفض ${result.rejected}`;
      fileDataForm.reset(); await loadProducts(); updateSummary(); toast('تم رفع ملف البيانات');
    } catch (error) { status.textContent = `تعذر رفع الملف: ${error.message}`; }
  });
  const policyFileForm = document.getElementById('policy-file-form');
  if (policyFileForm) policyFileForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = document.getElementById('policy-file-status');
    const fileInput = document.getElementById('policy-file');
    if (!fileInput.files.length) { status.textContent = 'اختر ملفًا أولًا'; return; }
    try {
      const response = await fetch('/api/dashboard/policies/import-file', { method: 'POST', body: new FormData(policyFileForm) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر رفع ملف السياسات');
      status.textContent = `تم استيراد ${result.imported} سجل ورفض ${result.rejected}`;
      policyFileForm.reset(); await loadPolicies(); await loadPolicyTrainingStatus(); toast('تم رفع بيانات سياسات الشركة');
    } catch (error) { status.textContent = `تعذر رفع الملف: ${error.message}`; }
  });
  const trainPolicies = document.getElementById('train-policies');
  if (trainPolicies) trainPolicies.addEventListener('click', async () => {
    const status = document.getElementById('policy-training-status');
    trainPolicies.disabled = true;
    status.textContent = 'جارٍ تجهيز النموذج...';
    status.className = 'training-status pending';
    try {
      const response = await fetch('/api/dashboard/policies/train', { method: 'POST' });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر التدريب');
      status.textContent = `اكتمل التدريب على ${result.records} سجل`;
      status.className = 'training-status completed';
      toast('اكتملت معالجة بيانات السياسات');
    } catch (error) {
      status.textContent = error.message === 'no_policy_data' ? 'ارفع بيانات السياسات أولًا' : `فشل التدريب: ${error.message}`;
      status.className = 'training-status pending';
    } finally { trainPolicies.disabled = false; }
  });
  loadPolicyTrainingStatus();
  updateSummary();
  document.getElementById('refresh-btn').addEventListener('click', () => { updateSummary(); loadMessages(); loadProducts(); toast('تم تحديث البيانات الحقيقية'); });
  document.getElementById('refresh-messages').addEventListener('click', () => { loadMessages(); toast('تم تحديث المحادثات'); });
  document.getElementById('refresh-products').addEventListener('click', () => { loadProducts(); toast('تم تحديث المنتجات'); });
  const syncDataApi = document.getElementById('sync-data-api');
  if (syncDataApi) syncDataApi.addEventListener('click', async () => {
    syncDataApi.disabled = true;
    try {
      const response = await fetch('/api/dashboard/products/sync', { method: 'POST' });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'تعذر الاتصال بالمصدر');
      await loadProducts(); updateSummary(); toast(`تمت مزامنة ${result.imported} سجل`);
    } catch (error) { toast(error.message === 'DATA_API_URL_not_configured' ? 'اضبط DATA_API_URL في ملف الخادم أولًا' : `تعذر المزامنة: ${error.message}`); }
    finally { syncDataApi.disabled = false; }
  });

  const forms = ['api-form', 'telegram-form', 'ai-form'];
  const fields = forms.flatMap(id => [...document.querySelectorAll(`#${id} input, #${id} select`)]);
  const loadSettings = () => { try { const values = JSON.parse(localStorage.getItem(storageKey) || '{}'); fields.forEach(field => { if (values[field.name] !== undefined) field.value = values[field.name]; }); } catch (_) {} };
  loadSettings();
  document.getElementById('save-settings').addEventListener('click', (event) => { event.preventDefault(); const values = {}; fields.forEach(field => { if (field.value) values[field.name] = field.value; }); localStorage.setItem(storageKey, JSON.stringify(values)); document.getElementById('settings-status').textContent = 'تم الحفظ محليًا؛ إعداد الخادم لم يتغير'; toast('تم حفظ النموذج في هذا المتصفح فقط'); });
  document.getElementById('clear-settings').addEventListener('click', (event) => { event.preventDefault(); localStorage.removeItem(storageKey); fields.forEach(field => { if (field.type === 'password') field.value = ''; }); document.getElementById('settings-status').textContent = 'تم مسح القيم المحلية'; toast('تم مسح الإعدادات من المتصفح'); });
})();
