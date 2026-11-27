const state = {
  all: [],
  filtered: [],
  selectedId: null,
  loading: false,
  meta: null,
};

const els = {
  refreshBtn: document.getElementById('refreshBtn'),
  searchInput: document.getElementById('searchInput'),
  statusFilter: document.getElementById('statusFilter'),
  resultsBody: document.getElementById('resultsBody'),
  stateBox: document.getElementById('stateBox'),
  detailContent: document.getElementById('detailContent'),
  visibleCount: document.getElementById('visibleCount'),
  metaCounts: document.getElementById('metaCounts'),
  metaDetails: document.getElementById('metaDetails'),
  updatedAt: document.getElementById('updatedAt'),
  statAll: document.getElementById('statAll'),
  statMatched: document.getElementById('statMatched'),
  statPossible: document.getElementById('statPossible'),
  statSingle: document.getElementById('statSingle'),
  rowTemplate: document.getElementById('rowTemplate'),
};

function statusClass(status) {
  return {
    matched: 'badge badge-matched',
    possible: 'badge badge-possible',
    api_only: 'badge badge-api',
    catalog_only: 'badge badge-catalog',
  }[status] || 'badge';
}

function statusText(status, label) {
  return label || status;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function displayName(item) {
  return item.api?.full_name || item.catalog?.full_name || 'Без имени';
}

function displaySpecialty(item) {
  return item.api?.specialty || item.catalog?.specialty || '—';
}

function displayExperience(item) {
  const api = item.api?.experience_years;
  const cat = item.catalog?.experience_years;
  const val = api ?? cat;
  return val == null ? '—' : `${val} лет`;
}

function sourcesLabel(item) {
  if (item.api && item.catalog) return 'Medical API + каталог';
  if (item.api) return 'Medical API';
  return 'Каталог врачей';
}

function normalizeSearch(s) {
  return (s || '').toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').trim();
}

function itemSearchBlob(item) {
  const parts = [
    item.api?.full_name, item.catalog?.full_name,
    item.api?.specialty, item.catalog?.specialty,
    item.catalog?.clinic, item.catalog?.price,
    item.status_label, item.reason,
  ];
  return normalizeSearch(parts.filter(Boolean).join(' '));
}

function applyFilters() {
  const q = normalizeSearch(els.searchInput.value);
  const status = els.statusFilter.value;
  state.filtered = state.all.filter(item => {
    if (status !== 'all' && item.status !== status) return false;
    if (q && !itemSearchBlob(item).includes(q)) return false;
    return true;
  });

  if (state.selectedId && !state.filtered.some(i => i.id === state.selectedId)) {
    state.selectedId = state.filtered[0]?.id ?? null;
  }
  if (!state.selectedId && state.filtered[0]) {
    state.selectedId = state.filtered[0].id;
  }
  render();
}

function setLoading(loading) {
  state.loading = loading;
  els.refreshBtn.disabled = loading;
  els.refreshBtn.classList.toggle('loading', loading);
  els.refreshBtn.querySelector('span:last-child').textContent = loading ? 'Загрузка...' : 'Обновить данные';
}

function setStateBox(type, message, detail = '') {
  if (!message) {
    els.stateBox.hidden = true;
    els.stateBox.innerHTML = '';
    els.stateBox.className = 'state-box';
    return;
  }
  els.stateBox.hidden = false;
  els.stateBox.className = `state-box state-${type}`;
  els.stateBox.innerHTML = `<div class="state-message">${escapeHtml(message)}</div>${detail ? `<div class="state-detail">${escapeHtml(detail)}</div>` : ''}`;
}

function updateStats(counts) {
  els.statAll.textContent = counts?.all ?? '—';
  els.statMatched.textContent = counts?.matched ?? '—';
  els.statPossible.textContent = counts?.possible ?? '—';
  els.statSingle.textContent = (counts?.api_only ?? 0) + (counts?.catalog_only ?? 0);
}

function render() {
  els.resultsBody.innerHTML = '';
  els.visibleCount.textContent = `${state.filtered.length} из ${state.all.length}`;

  if (state.loading) {
    setStateBox('loading', 'Загружаем данные из Medical API и каталога врачей...', 'Это может занять несколько секунд.');
  } else if (!state.all.length) {
    setStateBox('empty', 'Данные не загружены.', 'Нажмите «Обновить данные», чтобы попробовать снова.');
  } else if (!state.filtered.length) {
    setStateBox('empty', 'Ничего не найдено.', 'Измените поисковый запрос или фильтр по статусу.');
  } else {
    setStateBox('', '');
  }

  for (const item of state.filtered) {
    const frag = els.rowTemplate.content.cloneNode(true);
    const tr = frag.querySelector('tr');
    tr.dataset.id = item.id;
    tr.tabIndex = 0;
    tr.classList.toggle('selected', item.id === state.selectedId);
    tr.querySelector('[data-cell="status"]').innerHTML = `<span class="${statusClass(item.status)}">${escapeHtml(statusText(item.status, item.status_label))}</span>`;
    tr.querySelector('[data-cell="name"]').innerHTML = `<div class="name-cell">${escapeHtml(displayName(item))}</div>${item.reason ? `<div class="reason-inline">${escapeHtml(item.reason)}</div>` : ''}`;
    tr.querySelector('[data-cell="specialty"]').textContent = displaySpecialty(item);
    tr.querySelector('[data-cell="experience"]').textContent = displayExperience(item);
    tr.querySelector('[data-cell="sources"]').innerHTML = `<span class="sources-pill">${escapeHtml(sourcesLabel(item))}</span>`;
    tr.addEventListener('click', () => { state.selectedId = item.id; render(); });
    tr.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); state.selectedId = item.id; render(); }
    });
    els.resultsBody.appendChild(frag);
  }

  renderDetail(state.filtered.find(i => i.id === state.selectedId) || null);
}

function diffClass(different) {
  return different ? 'diff diff-different' : 'diff';
}

function valueOrDash(v) {
  if (v == null || String(v).trim() === '') return '—';
  return String(v);
}

function renderDetail(item) {
  if (!item) {
    els.detailContent.innerHTML = '<div class="detail-empty">Выберите врача из списка, чтобы увидеть данные из обоих источников рядом.</div>';
    return;
  }

  const fields = item.fields || [];
  const rows = fields.map(f => `
    <tr>
      <th>${escapeHtml(f.label)}</th>
      <td class="${diffClass(f.different)}">${escapeHtml(valueOrDash(f.api))}</td>
      <td class="${diffClass(f.different)}">${escapeHtml(valueOrDash(f.catalog))}</td>
    </tr>
  `).join('');

  const extraCatalog = [];
  if (item.catalog?.clinic) extraCatalog.push(`<div class="extra-item"><span class="extra-label">Клиника</span><span class="extra-value">${escapeHtml(item.catalog.clinic)}</span></div>`);
  if (item.catalog?.price) extraCatalog.push(`<div class="extra-item"><span class="extra-label">Публичная цена</span><span class="extra-value">${escapeHtml(item.catalog.price)}</span></div>`);
  if (item.catalog?.url) extraCatalog.push(`<div class="extra-item"><span class="extra-label">Страница в каталоге</span><a class="extra-link" href="${escapeHtml(item.catalog.url)}" target="_blank" rel="noopener noreferrer">Открыть</a></div>`);

  const reason = item.reason ? `<div class="reason-box"><strong>Почему это не точное совпадение:</strong> ${escapeHtml(item.reason)}</div>` : '';
  const sourceBadges = `
    <div class="detail-badges">
      <span class="${statusClass(item.status)}">${escapeHtml(item.status_label)}</span>
      ${item.api ? '<span class="badge badge-source">Medical API</span>' : ''}
      ${item.catalog ? '<span class="badge badge-source">Каталог врачей</span>' : ''}
    </div>`;

  els.detailContent.innerHTML = `
    <div class="detail-header">
      <h3 class="detail-name">${escapeHtml(displayName(item))}</h3>
      ${sourceBadges}
      ${reason}
    </div>

    <div class="compare-table-wrap">
      <table class="compare-table">
        <thead>
          <tr>
            <th>Поле</th>
            <th>Medical API</th>
            <th>Каталог врачей</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>

    ${extraCatalog.length ? `<div class="extra-block"><h4>Дополнительно из каталога</h4><div class="extra-grid">${extraCatalog.join('')}</div></div>` : ''}
    <div class="detail-note">${item.api && item.catalog ? 'Значения, которые различаются между источниками, выделены цветом.' : 'Запись найдена только в одном источнике, поэтому сравнение неполное.'}</div>
  `;
}

async function loadData() {
  setLoading(true);
  setStateBox('loading', 'Загружаем данные из Medical API и каталога врачей...', 'Это может занять несколько секунд.');
  try {
    const resp = await fetch('/api/data', { headers: { 'Accept': 'application/json' } });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      throw new Error(data.error || `Ошибка сервера: ${resp.status}`);
    }

    state.all = (data.matches || []).map((item, idx) => ({ ...item, id: String(idx) }));
    state.meta = data.meta || null;
    updateStats(data.counts || {});
    els.metaCounts.textContent = `Medical API: ${data.meta?.api_count ?? '—'} · Каталог: ${data.meta?.catalog_count ?? '—'}`;
    els.metaDetails.textContent = data.meta?.duration_ms ? `Загрузка заняла ${data.meta.duration_ms} мс` : '';
    els.updatedAt.textContent = `Обновлено: ${new Date().toLocaleString('ru-RU')}`;

    state.selectedId = state.all[0]?.id ?? null;
    applyFilters();
  } catch (err) {
    state.all = [];
    state.filtered = [];
    state.selectedId = null;
    state.meta = null;
    updateStats({ all: 0, matched: 0, possible: 0, api_only: 0, catalog_only: 0 });
    els.metaCounts.textContent = 'Данные недоступны';
    els.metaDetails.textContent = '';
    render();
    setStateBox('error', 'Не удалось загрузить данные.', err.message || 'Проверьте подключение, ключ API и доступность источников.');
  } finally {
    setLoading(false);
    if (state.all.length || els.stateBox.classList.contains('state-error')) {
      // render already set appropriate state; avoid overriding error
      if (state.all.length) applyFilters();
    }
  }
}

els.refreshBtn.addEventListener('click', loadData);
els.searchInput.addEventListener('input', applyFilters);
els.statusFilter.addEventListener('change', applyFilters);

loadData();
