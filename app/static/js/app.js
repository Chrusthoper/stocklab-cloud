/* StockLab — frontend Vanilla JS. Todos los datos vienen de la API real. */
'use strict';

const API = '/api';
const PAGE_SIZE = 10;

const state = {
  page: 1,
  q: '',
  lowStock: false,
  pages: 0,
  total: 0,
  editingId: null,
  loading: false,
};

/* ------------------------------------------------------------------ */
/* Utilidades HTTP                                                     */
/* ------------------------------------------------------------------ */
class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

function describeValidation(body) {
  // FastAPI: { detail: [{ loc: [...], msg, type }] }
  if (body && Array.isArray(body.detail)) {
    return body.detail
      .map((item) => {
        const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : 'campo';
        return `${field}: ${item.msg}`;
      })
      .join(' · ');
  }
  if (body && typeof body.detail === 'string') return body.detail;
  return 'Error inesperado en la petición.';
}

async function request(path, options = {}) {
  const config = {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  };
  let response;
  try {
    response = await fetch(API + path, config);
  } catch (err) {
    throw new ApiError(0, 'No se pudo contactar con el servidor (¿está en ejecución?).');
  }
  if (response.status === 204) return null;

  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = { detail: text.slice(0, 200) };
    }
  }
  if (!response.ok) {
    throw new ApiError(response.status, describeValidation(body));
  }
  return body;
}

/* ------------------------------------------------------------------ */
/* Formato                                                             */
/* ------------------------------------------------------------------ */
const moneyFmt = new Intl.NumberFormat('es-MX', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const intFmt = new Intl.NumberFormat('es-MX');

const fmtMoney = (value) => '$' + moneyFmt.format(Number(value) || 0);
const fmtInt = (value) => intFmt.format(Number(value) || 0);
const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' });
};

/* ------------------------------------------------------------------ */
/* Toast                                                               */
/* ------------------------------------------------------------------ */
let toastTimer = null;
function toast(message, kind = 'ok') {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.className = 'toast ' + kind;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 4200);
}

/* ------------------------------------------------------------------ */
/* Estado del servidor                                                 */
/* ------------------------------------------------------------------ */
async function refreshHealth() {
  const healthPill = document.getElementById('health-status');
  const dbPill = document.getElementById('db-status');

  try {
    const health = await request('/health');
    healthPill.textContent = 'API: en línea';
    healthPill.className = 'pill pill-ok';
    document.getElementById('kpi-uptime').textContent =
      fmtInt(Math.round(health.uptime_seconds)) + ' s';
    document.getElementById('kpi-version').textContent = 'versión ' + health.version;
  } catch (err) {
    healthPill.textContent = 'API: sin conexión';
    healthPill.className = 'pill pill-error';
  }

  try {
    const db = await request('/health/db');
    dbPill.textContent = `BD: ${db.database} · ${db.latency_ms} ms`;
    dbPill.className = 'pill ' + (db.status === 'ok' ? 'pill-ok' : 'pill-error');
  } catch (err) {
    dbPill.textContent = 'BD: no disponible';
    dbPill.className = 'pill pill-error';
  }
}

/* ------------------------------------------------------------------ */
/* Resumen del inventario                                              */
/* ------------------------------------------------------------------ */
async function loadSummary() {
  try {
    const summary = await request('/products/summary');
    document.getElementById('kpi-products').textContent = fmtInt(summary.total_products);
    document.getElementById('kpi-low').textContent = fmtInt(summary.low_stock_products);
    document.getElementById('kpi-value').textContent = fmtMoney(summary.inventory_value);
    document.getElementById('kpi-units').textContent =
      fmtInt(summary.total_units) + ' unidades en total';
  } catch (err) {
    toast('No se pudo cargar el resumen: ' + err.message, 'error');
  }
}

/* ------------------------------------------------------------------ */
/* Tabla de productos                                                  */
/* ------------------------------------------------------------------ */
function cell(text, className) {
  const td = document.createElement('td');
  if (className) td.className = className;
  td.textContent = text;
  return td;
}

function nameCell(product) {
  const td = document.createElement('td');
  const wrap = document.createElement('div');
  wrap.className = 'cell-name';
  const title = document.createElement('span');
  title.textContent = product.name;
  if (product.low_stock) {
    const badge = document.createElement('span');
    badge.className = 'badge badge-low';
    badge.textContent = 'stock bajo';
    title.appendChild(badge);
  }
  wrap.appendChild(title);
  const sub = document.createElement('small');
  sub.textContent = product.description || 'sin descripción · creado ' + fmtDate(product.created_at);
  wrap.appendChild(sub);
  td.appendChild(wrap);
  return td;
}

function actionsCell(product) {
  const td = document.createElement('td');
  td.className = 'right';
  const edit = document.createElement('button');
  edit.className = 'btn btn-sm';
  edit.textContent = 'Editar';
  edit.addEventListener('click', () => openDialog(product));

  const remove = document.createElement('button');
  remove.className = 'btn btn-sm btn-danger';
  remove.textContent = 'Eliminar';
  remove.style.marginLeft = '6px';
  remove.addEventListener('click', () => deleteProduct(product));

  td.append(edit, remove);
  return td;
}

function renderProducts(payload) {
  const tbody = document.getElementById('products-body');
  tbody.replaceChildren();

  if (!payload.items.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 8;
    td.className = 'empty';
    td.textContent = payload.total === 0
      ? 'Aún no hay productos. Crea el primero con «+ Nuevo producto».'
      : 'Ningún producto coincide con los filtros.';
    tr.appendChild(td);
    tbody.appendChild(tr);
  }

  for (const product of payload.items) {
    const tr = document.createElement('tr');
    tr.appendChild(nameCell(product));
    tr.appendChild(cell(product.sku, 'sku'));
    tr.appendChild(cell(fmtInt(product.quantity), 'num'));
    tr.appendChild(cell(fmtInt(product.min_stock), 'num'));
    tr.appendChild(cell(fmtInt(product.daily_demand), 'num'));
    tr.appendChild(cell(fmtMoney(product.unit_price), 'num'));
    tr.appendChild(cell(fmtMoney(product.total_value), 'num'));
    tr.appendChild(actionsCell(product));
    tbody.appendChild(tr);
  }

  state.pages = payload.pages;
  state.total = payload.total;

  const from = payload.total === 0 ? 0 : (payload.page - 1) * payload.page_size + 1;
  const to = Math.min(payload.page * payload.page_size, payload.total);
  document.getElementById('page-info').textContent =
    `Mostrando ${from}–${to} de ${payload.total} · valor en página ${fmtMoney(payload.inventory_value)}`;

  document.getElementById('btn-prev').disabled = payload.page <= 1;
  document.getElementById('btn-next').disabled = payload.page >= payload.pages || payload.pages === 0;
}

async function loadProducts() {
  if (state.loading) return;
  state.loading = true;
  const tbody = document.getElementById('products-body');
  tbody.innerHTML = '<tr><td colspan="8" class="empty">Cargando productos…</td></tr>';

  const params = new URLSearchParams({
    page: String(state.page),
    page_size: String(PAGE_SIZE),
    low_stock_only: String(state.lowStock),
  });
  if (state.q) params.set('q', state.q);

  try {
    const payload = await request('/products?' + params.toString());
    if (state.page > payload.pages && payload.pages > 0) {
      state.page = payload.pages;
      state.loading = false;
      return loadProducts();
    }
    renderProducts(payload);
  } catch (err) {
    tbody.innerHTML = '';
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 8;
    td.className = 'empty';
    td.textContent = 'Error al cargar productos: ' + err.message;
    tr.appendChild(td);
    tbody.appendChild(tr);
    toast('Error al cargar productos: ' + err.message, 'error');
  } finally {
    state.loading = false;
  }
}

async function refreshAll() {
  await Promise.all([loadSummary(), loadProducts()]);
}

/* ------------------------------------------------------------------ */
/* Alta / edición / borrado                                            */
/* ------------------------------------------------------------------ */
const dialog = document.getElementById('product-dialog');
const form = document.getElementById('product-form');
const formError = document.getElementById('form-error');

function openDialog(product = null) {
  state.editingId = product ? product.id : null;
  form.reset();
  formError.hidden = true;
  document.getElementById('dialog-title').textContent = product ? 'Editar producto' : 'Nuevo producto';

  if (product) {
    form.elements.name.value = product.name;
    form.elements.sku.value = product.sku;
    form.elements.description.value = product.description || '';
    form.elements.quantity.value = product.quantity;
    form.elements.min_stock.value = product.min_stock;
    form.elements.daily_demand.value = product.daily_demand;
    form.elements.unit_price.value = product.unit_price;
  }
  dialog.showModal();
}

document.getElementById('btn-new').addEventListener('click', () => openDialog(null));
document.getElementById('btn-cancel').addEventListener('click', () => dialog.close());
document.getElementById('btn-close').addEventListener('click', () => dialog.close());

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  formError.hidden = true;

  const payload = {
    name: form.elements.name.value.trim(),
    sku: form.elements.sku.value.trim(),
    description: form.elements.description.value.trim() || null,
    quantity: Number(form.elements.quantity.value || 0),
    min_stock: Number(form.elements.min_stock.value || 0),
    daily_demand: Number(form.elements.daily_demand.value || 0),
    unit_price: Number(form.elements.unit_price.value || 0),
  };

  const saveBtn = document.getElementById('btn-save');
  saveBtn.disabled = true;
  const original = saveBtn.textContent;
  saveBtn.innerHTML = '<span class="spinner"></span>Guardando…';

  try {
    if (state.editingId) {
      await request('/products/' + state.editingId, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      toast('Producto actualizado correctamente.', 'ok');
    } else {
      await request('/products', { method: 'POST', body: JSON.stringify(payload) });
      toast('Producto creado correctamente.', 'ok');
    }
    dialog.close();
    state.page = state.editingId ? state.page : 1;
    await refreshAll();
  } catch (err) {
    formError.textContent = err.message;
    formError.hidden = false;
  } finally {
    saveBtn.disabled = false;
    saveBtn.textContent = original;
  }
});

async function deleteProduct(product) {
  const confirmed = window.confirm(
    `¿Eliminar "${product.name}" (${product.sku})? Esta acción no se puede deshacer.`
  );
  if (!confirmed) return;

  try {
    await request('/products/' + product.id, { method: 'DELETE' });
    toast('Producto eliminado.', 'ok');
    await refreshAll();
  } catch (err) {
    toast('No se pudo eliminar: ' + err.message, 'error');
  }
}

/* ------------------------------------------------------------------ */
/* Filtros y paginación                                                */
/* ------------------------------------------------------------------ */
let searchTimer = null;
document.getElementById('search').addEventListener('input', (event) => {
  const value = event.target.value.trim();
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.q = value;
    state.page = 1;
    loadProducts();
  }, 280);
});

document.getElementById('filter-low').addEventListener('change', (event) => {
  state.lowStock = event.target.checked;
  state.page = 1;
  loadProducts();
});

document.getElementById('btn-prev').addEventListener('click', () => {
  if (state.page > 1) {
    state.page -= 1;
    loadProducts();
  }
});

document.getElementById('btn-next').addEventListener('click', () => {
  if (state.page < state.pages) {
    state.page += 1;
    loadProducts();
  }
});

/* ------------------------------------------------------------------ */
/* Procesamiento intensivo                                             */
/* ------------------------------------------------------------------ */
const cpuButton = document.getElementById('btn-cpu');
const cpuProgress = document.getElementById('cpu-progress');
const cpuBar = cpuProgress.querySelector('.progress-bar');
const cpuResult = document.getElementById('cpu-result');
const cpuTimerLabel = document.getElementById('cpu-timer');

cpuButton.addEventListener('click', async () => {
  const duration = Number(document.getElementById('duration').value);
  const startedAt = performance.now();

  cpuButton.disabled = true;
  cpuButton.innerHTML = '<span class="spinner"></span>Calculando…';
  cpuResult.hidden = true;
  cpuProgress.hidden = false;
  cpuBar.style.width = '2%';

  const tick = setInterval(() => {
    const elapsed = (performance.now() - startedAt) / 1000;
    cpuTimerLabel.textContent = `${elapsed.toFixed(1)} s transcurridos (objetivo ${duration} s)`;
    const ratio = Math.min(elapsed / duration, 0.96);
    cpuBar.style.width = (ratio * 100).toFixed(1) + '%';
  }, 100);

  try {
    const data = await request(`/analytics/cpu-task?duration_seconds=${duration}`, {
      method: 'POST',
    });
    cpuBar.style.width = '100%';
    document.getElementById('cpu-status').textContent = data.status;
    document.getElementById('cpu-iterations').textContent = fmtInt(data.iterations);
    document.getElementById('cpu-primes').textContent = fmtInt(data.primes_found);
    document.getElementById('cpu-checksum').textContent = fmtInt(data.checksum);
    document.getElementById('cpu-elapsed').textContent =
      `${data.elapsed_seconds.toFixed(3)} s (petición completa ${data.request_seconds.toFixed(3)} s)`;
    document.getElementById('cpu-thread').textContent =
      `${data.thread_name} · ${data.executed_in}`;
    cpuResult.hidden = false;
    toast(`Cálculo finalizado: ${fmtInt(data.iterations)} iteraciones en ${data.elapsed_seconds.toFixed(3)} s.`, 'ok');
  } catch (err) {
    toast('El cálculo falló: ' + err.message, 'error');
  } finally {
    clearInterval(tick);
    setTimeout(() => {
      cpuProgress.hidden = true;
      cpuBar.style.width = '0%';
    }, 600);
    cpuTimerLabel.textContent = '';
    cpuButton.disabled = false;
    cpuButton.textContent = 'Ejecutar cálculo';
  }
});

/* ------------------------------------------------------------------ */
/* Arranque                                                            */
/* ------------------------------------------------------------------ */
(async function init() {
  await refreshHealth();
  await refreshAll();
  setInterval(refreshHealth, 15000);
})();
