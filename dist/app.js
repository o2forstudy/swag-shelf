'use strict';

const storageKey = 'swag-shelf-collection-v1';
const byId = (id) => document.getElementById(id);
const search = byId('search');
const brandFilter = byId('brand-filter');
const statusFilter = byId('status-filter');
const items = byId('items');
const editor = byId('editor');
const form = byId('swag-form');
const notice = byId('notice');
let editingId = null;
let collection = [];
let storageReadable = true;

function announce(message) {
  notice.hidden = false;
  notice.textContent = message;
}

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
  if (!Array.isArray(saved)) throw new Error('Invalid collection');
  collection = saved;
} catch {
  storageReadable = false;
  announce('Your saved collection could not be opened. Check this browser’s storage settings.');
}

function saveCollection(nextCollection) {
  if (!storageReadable) return false;
  try {
    localStorage.setItem(storageKey, JSON.stringify(nextCollection));
  } catch {
    return false;
  }
  collection = nextCollection;
  render();
  return true;
}

function element(tag, content, className) {
  const node = document.createElement(tag);
  node.textContent = content;
  if (className) node.className = className;
  return node;
}

function makeCard(item) {
  const card = element('article', '', 'card');
  const badge = element('span', item.status, 'badge');
  badge.dataset.status = item.status;
  card.append(element('h3', item.name), element('p', item.brand), badge);
  if (item.notes) card.append(element('p', item.notes));

  const actions = element('div', '', 'actions');
  const edit = element('button', 'Edit', 'secondary');
  edit.setAttribute('aria-label', 'Edit ' + item.name);
  edit.addEventListener('click', () => openEditor(item));
  const remove = element('button', 'Delete', 'secondary');
  remove.setAttribute('aria-label', 'Delete ' + item.name);
  remove.addEventListener('click', () => {
    if (!window.confirm('Delete “' + item.name + '” from your collection?')) return;
    if (saveCollection(collection.filter(({ id }) => id !== item.id))) {
      announce('Item deleted.');
      document.querySelector('[data-add]').focus();
    } else {
      announce('The item could not be deleted from browser storage.');
    }
  });
  actions.append(edit, remove);
  card.append(actions);
  return card;
}

function render() {
  byId('total').textContent = collection.length;
  byId('transit').textContent = collection.filter(({ status }) => status === 'On the way').length;
  byId('received').textContent = collection.filter(({ status }) => status === 'Received').length;

  const currentBrand = brandFilter.value;
  const brands = new Map();
  for (const { brand } of collection) brands.set(brand.toLowerCase(), brand);
  brandFilter.replaceChildren(new Option('All brands', ''));
  for (const brand of [...brands.values()].sort((a, b) => a.localeCompare(b))) {
    brandFilter.add(new Option(brand, brand.toLowerCase()));
  }
  brandFilter.value = brands.has(currentBrand) ? currentBrand : '';

  const query = search.value.trim().toLowerCase();
  const visible = collection.filter((item) => {
    const brand = item.brand.toLowerCase();
    return (!brandFilter.value || brand === brandFilter.value)
      && (!statusFilter.value || item.status === statusFilter.value)
      && [item.name, item.brand, item.notes].some((value) => value.toLowerCase().includes(query));
  });
  items.replaceChildren(...visible.map(makeCard));
  byId('empty').hidden = visible.length > 0;
  const hasItems = collection.length > 0;
  byId('empty-title').textContent = hasItems ? 'No matching swag' : 'Your shelf is empty';
  byId('empty-copy').textContent = hasItems ? 'Try a different search or filter.' : 'Add your first item from Google, Microsoft, or any brand.';
  byId('empty-add').hidden = hasItems;
}

function openEditor(item) {
  editingId = item?.id ?? null;
  form.reset();
  byId('editor-title').textContent = item ? 'Edit swag' : 'Add swag';
  byId('form-error').textContent = '';
  form.elements.itemName.value = item?.name ?? '';
  form.elements.brand.value = item?.brand ?? '';
  form.elements.status.value = item?.status ?? 'Wishlist';
  form.elements.notes.value = item?.notes ?? '';
  editor.showModal();
  form.elements.itemName.focus();
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const name = form.elements.itemName.value.trim();
  const brand = form.elements.brand.value.trim();
  if (!name || !brand) {
    byId('form-error').textContent = 'Enter an item name and a brand.';
    form.elements[name ? 'brand' : 'itemName'].focus();
    return;
  }

  const item = {
    id: editingId ?? (globalThis.crypto?.randomUUID?.() ?? Date.now() + '-' + Math.random()),
    name,
    brand,
    status: form.elements.status.value,
    notes: form.elements.notes.value.trim(),
  };
  const nextCollection = editingId
    ? collection.map((existing) => existing.id === editingId ? item : existing)
    : [item, ...collection];
  if (!saveCollection(nextCollection)) {
    byId('form-error').textContent = 'Your changes could not be saved. Check this browser’s storage settings.';
    return;
  }
  search.value = '';
  brandFilter.value = '';
  statusFilter.value = '';
  render();
  editor.close();
  document.querySelector('[data-add]').focus();
  announce(editingId ? 'Changes saved.' : 'Swag added.');
});

document.querySelectorAll('[data-add]').forEach((button) => {
  button.addEventListener('click', () => openEditor());
});
byId('cancel').addEventListener('click', () => editor.close());
search.addEventListener('input', render);
brandFilter.addEventListener('change', render);
statusFilter.addEventListener('change', render);
window.addEventListener('storage', (event) => {
  if (event.key !== storageKey && event.key !== null) return;
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
    if (!Array.isArray(saved)) throw new Error('Invalid collection');
    collection = saved;
    storageReadable = true;
    render();
  } catch {
    storageReadable = false;
    announce('Your saved collection could not be opened.');
  }
});
render();

const feed = byId('opportunity-feed');
const participation = byId('participation');
function applyParticipation() {
  feed.contentWindow.postMessage({type: 'swag-participation', mode: participation.value}, '*');
}
participation.addEventListener('change', applyParticipation);
feed.addEventListener('load', applyParticipation);
window.addEventListener('message', (event) => {
  if (event.source === feed.contentWindow && event.data?.type === 'swag-feed-height'
      && Number.isFinite(event.data.height) && event.data.height > 0) {
    feed.style.height = Math.ceil(event.data.height + 2) + 'px';
  }
});
function refreshOpportunities() {
  if (!document.hidden && document.activeElement !== feed) {
    feed.src = 'opportunities.html?updated=' + Date.now();
  }
}
window.addEventListener('focus', refreshOpportunities);
setInterval(refreshOpportunities, 300000);
