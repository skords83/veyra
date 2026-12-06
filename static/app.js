const byId = id => document.getElementById(id);
const search = byId('search');
const stock = byId('stock');
const catalog = byId('catalog');
const productForm = byId('product-form');
const spoolForm = byId('spool-form');
const tagForm = byId('tag-form');
const productDialog = byId('product-dialog');
const spoolDialog = byId('spool-dialog');
const grams = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 });
const pageSize = 12;
let offset = 0;
let catalogRequest;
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
  return { item, main };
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
      const { item } = row(title, subtitle, product.color_hex);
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

async function loadStock() {
  message(stock, 'Spulen werden geladen …');
  try {
    const spools = await request('/spools');
    const locations = new Set(spools.map(spool => spool.location).filter(Boolean));
    byId('summary').textContent = [
      spools.length === 1 ? '1 Spule' : spools.length + ' Spulen',
      locations.size === 1 ? '1 Lagerort' : locations.size + ' Lagerorte',
    ].join(' · ');
    stock.replaceChildren();
    for (const spool of spools) {
      const remaining = spool.remaining_weight_g == null
        ? 'Restmenge unbekannt' : grams.format(spool.remaining_weight_g) + ' g übrig';
      const subtitle = [spool.color, remaining, spool.location, spool.nfc_uid ? 'NFC' : null]
        .filter(Boolean).join(' · ');
      const { item, main } = row(spool.product, subtitle, spool.color_hex);
      if (spool.remaining_weight_g != null) {
        const progress = element('progress');
        progress.max = spool.initial_weight_g;
        progress.value = spool.remaining_weight_g;
        progress.setAttribute('aria-label', 'Restmenge relativ zur Nennfüllmenge');
        main.append(progress);
      }
      item.append(action('Bearbeiten', () => openSpool(null, spool)));
      stock.append(item);
    }
    if (!spools.length) message(stock, 'Dein Bestand ist leer. Wähle im Katalog ein Filament zur Erfassung.');
  } catch (error) {
    byId('summary').textContent = 'Bestand derzeit nicht verfügbar';
    message(stock, 'Spulen konnten nicht geladen werden. ' + error.message);
    stock.append(action('Erneut laden', loadStock));
  }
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

function openSpool(product, spool = null) {
  editingSpool = spool;
  selectedProduct = product;
  spoolForm.reset();
  tagForm.reset();
  status(spoolForm);
  status(tagForm);
  byId('spool-heading').textContent = spool ? 'Spule bearbeiten' : 'Spulen erfassen';
  byId('selection').textContent = spool
    ? [spool.product, spool.color].filter(Boolean).join(' · ')
    : [product.brand, product.name, product.color_name].filter(Boolean).join(' · ');
  byId('quantity').hidden = Boolean(spool);
  tagForm.hidden = !spool;
  byId('remove').hidden = !spool;
  byId('remove').textContent = 'Spule löschen';
  byId('unlink').disabled = !spool?.nfc_uid;
  if (spool) {
    for (const key of ['initial_weight_g', 'remaining_weight_g', 'tare_weight_g', 'location', 'condition']) {
      spoolForm.elements[key].value = spool[key] ?? '';
    }
    tagForm.elements.uid.value = spool.nfc_uid ?? '';
  }
  spoolDialog.showModal();
}

submit(spoolForm, async values => {
  const body = {
    product_id: editingSpool?.product_id ?? selectedProduct.id,
    initial_weight_g: Number(values.initial_weight_g),
    remaining_weight_g: values.remaining_weight_g === '' ? null : Number(values.remaining_weight_g),
    tare_weight_g: values.tare_weight_g === '' ? null : Number(values.tare_weight_g),
    location: values.location,
    condition: values.condition || null,
  };
  let result;
  if (editingSpool) {
    editingSpool = await request('/spools/' + editingSpool.id, { method: 'PUT', body });
    result = 'Spule gespeichert.';
  } else {
    const { ids } = await request('/spools/batch', { method: 'POST', body: { ...body, quantity: Number(values.quantity) } });
    result = ids.length === 1 ? 'Eine Spule erfasst.' : ids.length + ' Spulen erfasst.';
  }
  await loadStock();
  status(spoolForm, result);
});

submit(tagForm, async body => {
  const data = await request('/spools/' + editingSpool.id + '/nfc', { method: 'POST', body });
  tagForm.elements.uid.value = data.uid;
  byId('unlink').disabled = false;
  await loadStock();
  status(tagForm, 'Tag gespeichert.');
});

async function remove(methodPath, button, onSuccess) {
  if (spoolDialog.dataset.busy) return;
  button.disabled = true;
  spoolDialog.dataset.busy = 'true';
  try {
    await request('/spools/' + editingSpool.id + methodPath, { method: 'DELETE' });
    onSuccess();
    await loadStock();
  } catch (error) {
    status(methodPath ? tagForm : spoolForm, error.message);
    button.disabled = false;
  } finally {
    delete spoolDialog.dataset.busy;
  }
}

byId('unlink').addEventListener('click', event => {
  remove('/nfc', event.currentTarget, () => {
    tagForm.reset();
    status(tagForm, 'Tag gelöst.');
  });
});
byId('remove').addEventListener('click', event => {
  if (confirm('Diese Spule aus dem Bestand entfernen?')) {
    const button = event.currentTarget;
    remove('', button, () => {
      button.disabled = false;
      spoolDialog.close();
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
loadCatalog();
loadStock();
