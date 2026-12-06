const byId = id => document.getElementById(id);
const search = byId('search');
const stock = byId('stock');
const stockControls = byId('stock-controls');
const stockFilters = [...stockControls.querySelectorAll('[data-filter]')];
const catalog = byId('catalog');
const productForm = byId('product-form');
const spoolForm = byId('spool-form');
const tagForm = byId('tag-form');
const productDialog = byId('product-dialog');
const spoolDialog = byId('spool-dialog');
const grams = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 });
const pageSize = 12;
const conditionLabels = { neu: 'Neu', angebrochen: 'Angebrochen', unbekannt: 'Unbekannt' };
const navigation = [...document.querySelectorAll('nav a')];
let catalogVisited = false;

function showView(focus = false) {
  const isCatalog = location.hash === '#katalog';
  const heading = byId('view-heading');
  heading.textContent = isCatalog ? 'Filamentkatalog' : 'Meine Spulen';
  byId('stock-view').hidden = isCatalog;
  byId('catalog-view').hidden = !isCatalog;
  byId('summary').hidden = isCatalog;
  byId('capture').hidden = isCatalog;
  for (const link of navigation) {
    if (link.hash === (isCatalog ? '#katalog' : '#bestand')) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  if (focus) {
    heading.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
  if (isCatalog && !catalogVisited) {
    catalogVisited = true;
    loadCatalog();
  }
}
let offset = 0;
let catalogRequest;
let stockRequest;
let spools = [];
let weightOnly = false;
const stockOrder = new Intl.Collator('de', { numeric: true, sensitivity: 'base' });
let selectedProduct;
let editingSpool;
let editingProduct;
let addingColorTo;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function action(text, handler, className) {
  const button = element('button', text, className);
  button.type = 'button';
  button.addEventListener('click', handler);
  return button;
}

function message(container, text) {
  container.replaceChildren(element('p', text, 'muted empty'));
}

async function request(path, { method = 'GET', body, signal } = {}) {
  const response = await fetch(path, {
    method, signal,
    ...(body === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  });
  if (response.status === 204) return;
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    const validation = Array.isArray(detail) && detail.map(error => error.msg).join(' · ');
    throw Error(validation || detail || 'Anfrage fehlgeschlagen');
  }
  return data;
}

function status(form, text = '') {
  form.querySelector('.status').textContent = text;
}

function submit(form, handler) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button:not([type]), button[type=submit]');
    const dialog = form.closest('dialog');
    if (dialog.dataset.busy) return;
    button.disabled = true;
    dialog.dataset.busy = 'true';
    status(form, 'Wird gespeichert …');
    try {
      await handler(Object.fromEntries(new FormData(form)));
    } catch (error) {
      status(form, error.message);
    } finally {
      button.disabled = false;
      delete dialog.dataset.busy;
    }
  });
}

function row(title, subtitle, color) {
  const item = element('article', null, 'row');
  const swatch = element('span', null, 'swatch');
  swatch.setAttribute('aria-hidden', 'true');
  if (/^#[0-9a-f]{6}$/i.test(color ?? '')) swatch.style.background = color;
  const main = element('div', null, 'row-main');
  main.append(element('p', title, 'row-title'), element('small', subtitle));
  item.append(swatch, main);
  return item;
}

async function loadCatalog() {
  catalogRequest?.abort();
  const controller = new AbortController();
  catalogRequest = controller;
  const query = new URLSearchParams(new FormData(search));
  query.set('limit', pageSize + 1);
  query.set('offset', offset);
  message(catalog, 'Katalog wird geladen …');
  byId('pagination').hidden = true;
  try {
    const products = await request('/products?' + query, { signal: controller.signal });
    catalog.replaceChildren();
    for (const product of products.slice(0, pageSize)) {
      const title = [product.brand, product.name].join(' · ');
      const source = { ofd: 'OFD', manual: 'Manuell', local: 'Lokale Ergänzung' }[product.source];
      const subtitle = [product.material, product.color_name, source].filter(Boolean).join(' · ');
      const item = row(title, subtitle, product.color_hex);
      const editLabel = product.source === 'local' ? 'Farbcode ändern' : 'Ändern';
      const edit = action(editLabel, () => openProduct(product));
      if (product.source !== 'local') edit.setAttribute('aria-label', title + ' ändern');
      const add = action('Erfassen', () => openSpool(product), 'primary');
      add.setAttribute('aria-label', title + ' erfassen');
      const actions = element('div', null, 'actions catalog-actions');
      actions.append(action('Farbe hinzufügen', () => openProduct(null, product)), edit, add);
      item.append(actions);
      catalog.append(item);
    }
    if (!products.length) message(catalog, 'Keine Filamente gefunden. Suche anpassen oder Filament anlegen.');
    byId('pagination').hidden = offset === 0 && products.length <= pageSize;
    byId('previous').disabled = offset === 0;
    byId('next').disabled = products.length <= pageSize;
  } catch (error) {
    if (error.name === 'AbortError') return;
    message(catalog, 'Katalog konnte nicht geladen werden. ' + error.message);
    catalog.append(action('Erneut laden', loadCatalog));
  }
}

function spoolCard(spool) {
  const title = [spool.brand, spool.name].join(' · ');
  const item = row(title, [spool.material || 'Material unbekannt', spool.color || 'Farbe unbekannt']
    .join(' · '), spool.color_hex);
  item.className = 'spool-card';
  const swatch = item.querySelector('.swatch');
  swatch.removeAttribute('aria-hidden');
  swatch.setAttribute('role', 'img');
  swatch.setAttribute('aria-label', spool.color_hex ? 'Farbvisualisierung' : 'Farbcode unbekannt');

  const details = [spool.location || 'Ohne Lagerort', conditionLabels[spool.condition]];
  if (spool.nfc_uid) details.push('NFC');
  if (spool.legacy_condition) details.push('Früherer Eintrag: ' + spool.legacy_condition);
  const metrics = element('div', null, 'spool-metrics');
  metrics.append(element('p', details.join(' · '), 'muted'));
  const known = spool.remaining_weight_g != null;
  metrics.append(element('p', known ? grams.format(spool.remaining_weight_g) + ' g übrig'
    : 'Restmenge unbekannt', known ? 'weight' : 'muted'));
  if (known) {
    const progress = element('progress');
    progress.max = spool.initial_weight_g;
    progress.value = spool.remaining_weight_g;
    progress.setAttribute('aria-label', 'Restmenge relativ zur Nennfüllmenge');
    metrics.append(progress);
  }
  item.append(metrics);
  if (spool.archived_at) {
    const date = new Date(spool.archived_at).toLocaleDateString('de-DE');
    item.append(element('small', 'Archiviert am ' + date));
  } else {
    const actions = element('div', null, 'actions spool-actions');
    const weight = action('Restmenge ändern', () => openSpool(null, spool, true));
    const edit = action('Bearbeiten', () => openSpool(null, spool));
    actions.append(weight, edit);
    item.append(actions);
  }
  return item;
}

function renderStock() {
  const controls = stockControls.elements;
  const terms = controls.q.value.toLocaleLowerCase('de').trim().split(/\s+/);
  const filtered = spools.filter(spool => {
    const haystack = [spool.brand, spool.name, spool.material, spool.color, spool.location, conditionLabels[spool.condition], spool.legacy_condition]
      .join(' ').toLocaleLowerCase('de');
    return terms.every(term => haystack.includes(term)) && stockFilters.every(filter =>
      !filter.value || (spool[filter.name] ? 'value:' + spool[filter.name] : 'missing') === filter.value);
  });
  const sort = controls.sort.value;
  filtered.sort((a, b) => {
    if (sort === 'remaining_weight_g') {
      return (b.remaining_weight_g ?? -1) - (a.remaining_weight_g ?? -1);
    }
    if (sort === 'updated_at') return b.updated_at.localeCompare(a.updated_at);
    return stockOrder.compare(a[sort] ?? '', b[sort] ?? '');
  });
  byId('stock-count').textContent = filtered.length + ' von ' + spools.length + ' Spulen';
  const hadCardFocus = stock.contains(document.activeElement);
  stock.replaceChildren(...filtered.map(spoolCard));
  if (hadCardFocus) controls.q.focus({ preventScroll: true });
  if (!filtered.length) {
    message(stock, spools.length ? 'Keine Spulen passen zur Suche oder zu den Filtern.'
      : controls.view.value === 'archive' ? 'Das Archiv ist leer.'
        : 'Dein Bestand ist leer. Wähle im Katalog ein Filament zur Erfassung.');
  }
}

async function loadStock() {
  stockRequest?.abort();
  const controller = new AbortController();
  stockRequest = controller;
  const archived = stockControls.elements.view.value === 'archive';
  stock.setAttribute('aria-busy', 'true');
  try {
    const data = await request(archived ? '/spools?archived=true' : '/spools', { signal: controller.signal });
    if (controller.signal.aborted) return;
    spools = data;
    if (!archived) {
      const locations = new Set(spools.map(spool => spool.location).filter(Boolean));
      byId('summary').textContent = [
        spools.length === 1 ? '1 aktive Spule' : spools.length + ' aktive Spulen',
        locations.size === 1 ? '1 Lagerort' : locations.size + ' Lagerorte',
      ].join(' · ');
    }
    for (const filter of stockFilters) {
      if (filter.name === 'condition') continue;
      const selected = filter.value;
      const values = [...new Set(spools.map(spool => spool[filter.name] || ''))].sort(stockOrder.compare);
      filter.replaceChildren(new Option('Alle', ''), ...values.map(value =>
        new Option(value || 'Ohne Angabe', value ? 'value:' + value : 'missing')));
      filter.value = [...filter.options].some(option => option.value === selected) ? selected : '';
    }
    renderStock();
  } catch (error) {
    if (controller.signal.aborted) return;
    spools = [];
    if (!archived) byId('summary').textContent = 'Bestand derzeit nicht verfügbar';
    byId('stock-count').textContent = '';
    message(stock, 'Spulen konnten nicht geladen werden. ' + error.message);
    stock.append(action('Erneut laden', loadStock));
  } finally {
    if (!controller.signal.aborted) stock.setAttribute('aria-busy', 'false');
  }
}

stockControls.addEventListener('submit', event => event.preventDefault());
stockControls.addEventListener('input', event => {
  if (event.target.name === 'view') {
    byId('stock-count').textContent = '';
    message(stock, 'Spulen werden geladen …');
    loadStock();
  } else if (stock.getAttribute('aria-busy') === 'false' && byId('stock-count').textContent) {
    renderStock();
  }
});

function stockNotice(text) {
  byId('stock-notice').textContent = text;
}

function previewColor() {
  const value = productForm.elements.color_hex.value;
  const valid = /^#[0-9a-f]{6}$/i.test(value);
  const preview = byId('color-preview');
  preview.style.background = valid ? value : '';
  preview.setAttribute('aria-label', valid ? 'Farbvorschau ' + value : 'Farbcode unbekannt');
}

productForm.elements.color_hex.addEventListener('input', previewColor);

function openProduct(product = null, line = null) {
  editingProduct = product;
  addingColorTo = line;
  productForm.reset();
  status(productForm);
  const localEdit = product?.source === 'local';
  byId('product-heading').textContent = line ? 'Farbe hinzufügen'
    : localEdit ? 'Farbcode ändern' : product ? 'Filament ändern' : 'Filament anlegen';
  const context = byId('product-line');
  context.hidden = !line && !localEdit;
  const selectedLine = line ?? product;
  context.textContent = selectedLine ? [
    selectedLine.line_brand, selectedLine.line_name, selectedLine.line_material, localEdit && product.color_name,
  ].filter(Boolean).join(' · ') : '';
  for (const key of ['brand', 'name', 'material', 'color_name', 'color_hex']) {
    const input = productForm.elements[key];
    input.disabled = (line || localEdit) && ['brand', 'name', 'material'].includes(key)
      || localEdit && key === 'color_name';
    input.closest('label').hidden = input.disabled;
    input.value = product?.[key] ?? '';
  }
  productForm.elements.color_name.required = Boolean(line);
  previewColor();
  productDialog.showModal();
}

submit(productForm, async values => {
  const data = Object.fromEntries(Object.entries(values).map(([field, value]) => [field, value.trim() || null]));
  if (addingColorTo) {
    const product = await request('/filament-products/' + encodeURIComponent(addingColorTo.filament_id) + '/variants',
      { method: 'POST', body: data });
    productDialog.close();
    openSpool(product);
    await loadCatalog();
    return;
  }
  if (editingProduct) {
    const changes = Object.fromEntries(Object.entries(data).filter(
      ([field, value]) => value !== editingProduct[field],
    ));
    await request('/products/' + editingProduct.id, { method: 'PATCH', body: changes });
  } else {
    const { id } = await request('/products', { method: 'POST', body: data });
    productDialog.close();
    openSpool({ ...data, id });
  }
  productDialog.close();
  await Promise.all([loadCatalog(), loadStock()]);
});

function openSpool(product, spool = null, quickWeight = false) {
  weightOnly = quickWeight;
  stockNotice('');
  editingSpool = spool;
  selectedProduct = product;
  spoolForm.reset();
  tagForm.reset();
  status(spoolForm);
  status(tagForm);
  byId('spool-heading').textContent = quickWeight ? 'Restmenge ändern' : spool ? 'Spule bearbeiten' : 'Spulen erfassen';
  byId('selection').textContent = spool
    ? [spool.product, spool.color].filter(Boolean).join(' · ')
    : [product.brand, product.name, product.color_name].filter(Boolean).join(' · ');
  for (const input of spoolForm.querySelectorAll('input, select')) {
    const hidden = input.name === 'quantity' ? Boolean(spool)
      : quickWeight && input.name !== 'remaining_weight_g';
    input.closest('label').hidden = hidden;
    input.disabled = hidden;
  }
  const legacy = byId('legacy-condition');
  legacy.hidden = !spool?.legacy_condition || quickWeight;
  legacy.textContent = spool?.legacy_condition ? 'Früherer Zustandseintrag: ' + spool.legacy_condition : '';
  tagForm.hidden = !spool || quickWeight;
  byId('remove').hidden = !spool || quickWeight;
  byId('unlink').disabled = !spool?.nfc_uid;
  if (spool) {
    for (const key of ['initial_weight_g', 'remaining_weight_g', 'tare_weight_g', 'location', 'condition']) {
      spoolForm.elements[key].value = spool[key] ?? '';
    }
    tagForm.elements.uid.value = spool.nfc_uid ?? '';
  }
  spoolDialog.showModal();
  if (quickWeight) spoolForm.elements.remaining_weight_g.select();
}

submit(spoolForm, async values => {
  const remaining = values.remaining_weight_g === '' ? null : Number(values.remaining_weight_g);
  let result = 'Spule gespeichert.';
  if (weightOnly) {
    await request('/spools/' + editingSpool.id, { method: 'PATCH', body: { remaining_weight_g: remaining } });
    result = 'Restmenge gespeichert.';
  } else {
    const body = {
      product_id: editingSpool?.product_id ?? selectedProduct.id,
      initial_weight_g: Number(values.initial_weight_g),
      remaining_weight_g: remaining,
      tare_weight_g: values.tare_weight_g === '' ? null : Number(values.tare_weight_g),
      location: values.location,
      condition: values.condition || null,
    };
    if (editingSpool) {
      await request('/spools/' + editingSpool.id, { method: 'PUT', body });
    } else {
      const { ids } = await request('/spools/batch', { method: 'POST', body: { ...body, quantity: Number(values.quantity) } });
      result = ids.length === 1 ? 'Eine Spule erfasst.' : ids.length + ' Spulen erfasst.';
      stockControls.elements.view.value = 'active';
      location.hash = '#bestand';
    }
  }
  spoolDialog.close();
  stockNotice(result);
  await loadStock();
});

submit(tagForm, async body => {
  const data = await request('/spools/' + editingSpool.id + '/nfc', { method: 'POST', body });
  tagForm.elements.uid.value = data.uid;
  byId('unlink').disabled = false;
  await loadStock();
  status(tagForm, 'Tag gespeichert.');
});

async function changeSpool(path, method, button, onSuccess) {
  if (spoolDialog.dataset.busy) return;
  button.disabled = true;
  spoolDialog.dataset.busy = 'true';
  try {
    await request('/spools/' + editingSpool.id + path, { method });
    onSuccess();
    await loadStock();
  } catch (error) {
    status(path === '/nfc' ? tagForm : spoolForm, error.message);
    button.disabled = false;
  } finally {
    delete spoolDialog.dataset.busy;
  }
}

byId('unlink').addEventListener('click', event => {
  changeSpool('/nfc', 'DELETE', event.currentTarget, () => {
    tagForm.reset();
    status(tagForm, 'Tag gelöst.');
  });
});
byId('remove').addEventListener('click', event => {
  if (!spoolDialog.dataset.busy && confirm('Diese Spule archivieren?')) {
    const button = event.currentTarget;
    changeSpool('/archive', 'POST', button, () => {
      button.disabled = false;
      spoolDialog.close();
      stockNotice('Spule archiviert.');
    });
  }
});

search.addEventListener('submit', event => {
  event.preventDefault();
  offset = 0;
  loadCatalog();
});
byId('previous').addEventListener('click', () => { offset -= pageSize; loadCatalog(); });
byId('next').addEventListener('click', () => { offset += pageSize; loadCatalog(); });
byId('manual').addEventListener('click', () => openProduct());
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('cancel', event => { if (dialog.dataset.busy) event.preventDefault(); });
  dialog.querySelector('[data-close]').addEventListener('click', () => {
    if (!dialog.dataset.busy) dialog.close();
  });
}
window.addEventListener('hashchange', () => showView(true));
showView();
loadStock();
