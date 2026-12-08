import {api, requestKey} from './api.js';
import {avatar, createCard, formatDate, labels, paintCard} from './cards.js';
import {canvas} from './canvas.js';
import {Layout} from './layout.js';
import {renderOverview} from './overview.js';
import {renderPresence} from './presence.js';
import {BoardSync} from './sync.js';

const $ = id => document.getElementById(id);
const surface = $('surface');
const viewport = $('viewport');
const dialog = $('card-dialog');
const editor = $('editor');
const input = $('comment-input');
const menu = $('account-menu');
const tools = {add: $('tool-add'), like: $('tool-like'), move: $('tool-move')};
const cardViews = new Map();
const layout = new Layout(surface);
const pendingLikes = new Map();
const pendingMoves = new Set();
const retryKeys = new Map();

let board;
let session;
let sync;
let connected = false;
let mode = 'add';
let draft;
let trigger;
let noticeTimer;
let layoutPending = false;
let paintedStats;

function expired() {
  surface.replaceChildren();
  $('members').replaceChildren();
  if (dialog.open) dialog.close();
  location.replace('/login');
}

function notice(message) {
  const node = $('notice');
  clearTimeout(noticeTimer);
  node.textContent = message;
  node.hidden = false;
  noticeTimer = setTimeout(() => { node.hidden = true; }, 5500);
}

function status() {
  $('sync-status').textContent = connected ?
    '已同步 ' + formatDate(board.updatedAt) : '正在重连';
  $('sync-status').dataset.connected = connected;
  if (draft && dialog.open) updateEditor();
}

function render() {
  status();
  if (!board) return;
  const grouped = board.layoutMode === 'grouped';
  if (paintedStats !== board.stats) {
    renderOverview($('segments'), $('breakdown'), board.stats);
    $('card-count').textContent = board.stats.total + ' 条评论';
    paintedStats = board.stats;
  }
  $('empty-wall').hidden = board.cards.size !== 0 || grouped;
  $('tool-layout').disabled = !connected || layoutPending;
  $('tool-layout').textContent = grouped ? '↶ 恢复自由布局' : '✦ 智能整理';
  tools.move.title = grouped ? '恢复自由布局后可拖动' : '拖动便签';
  tools.move.setAttribute('aria-disabled', grouped);
  surface.dataset.revision = board.revision;
  surface.dataset.updatedAt = board.updatedAt;
  for (const [id, view] of cardViews) {
    if (board.cards.has(id)) continue;
    navigation.removeCard(id);
    if (view.node.contains(document.activeElement)) viewport.focus({preventScroll: true});
    view.node.remove();
    cardViews.delete(id);
  }
  for (const card of board.cards.values()) {
    let view = cardViews.get(card.id);
    if (!view) {
      view = createCard(card, {open: openOrLike, like: toggleLike});
      cardViews.set(card.id, view);
    }
    const mine = card.author.id === session.user.id;
    const movable = mode === 'move' && mine && connected && !pendingMoves.has(card.id);
    const pending = pendingLikes.has(card.id);
    const flags = [movable, connected, pending, board.layoutMode].join(':');
    if (view.lastCard !== card || view.flags !== flags) {
      paintCard(view, card, {mine, movable, connected, pending, layout: board.layoutMode});
      view.lastCard = card;
      view.flags = flags;
    }
  }
  layout.render(board.cards.values(), cardViews, grouped);
  if (dialog.open && draft?.kind === 'read') renderRead();
}

function setMode(next) {
  if (next === 'move' && board?.layoutMode === 'grouped') {
    notice('请先恢复自由布局再拖动。');
    return;
  }
  mode = next;
  navigation.cancel();
  viewport.dataset.tool = next;
  for (const [name, button] of Object.entries(tools)) button.setAttribute('aria-pressed', name === next);
  render();
}

async function mutate(method, path, data, key = null) {
  if (!connected) throw new Error('正在同步，连接恢复后可继续操作。');
  const signature = JSON.stringify([method, path, data]);
  const id = key || retryKeys.get(signature) || requestKey();
  try {
    const result = await api(path, {method, data, key: id, csrf: session.csrfToken});
    retryKeys.delete(signature);
    return result;
  } catch (error) {
    if (error.status === 401) expired();
    if (error.status === 0 || error.status === 503) {
      if (retryKeys.size >= 64) retryKeys.delete(retryKeys.keys().next().value);
      retryKeys.set(signature, id);
    }
    if (error.status === 409 || error.status === 0) sync.reconcile();
    throw error;
  }
}

function showDialog(screen = null) {
  trigger = document.activeElement;
  dialog.classList.toggle('anchored', !!screen);
  if (screen) {
    dialog.style.setProperty('--editor-x', Math.max(12, Math.min(screen.x, innerWidth - 390)) + 'px');
    dialog.style.setProperty('--editor-y', Math.max(12, Math.min(screen.y, innerHeight - 365)) + 'px');
  }
  dialog.showModal();
}

function openOrLike(id) {
  if (mode === 'like' && board.cards.get(id).author.id !== session.user.id) toggleLike(id);
  else openRead(id);
}

function openRead(id) {
  draft = {kind: 'read', id};
  $('read-panel').hidden = false;
  $('read-error').hidden = true;
  editor.hidden = true;
  renderRead();
  showDialog();
}

function renderRead() {
  const card = board.cards.get(draft.id);
  if (!card) {
    dialog.close();
    notice('便签已删除。');
    return;
  }
  $('dialog-title').textContent = '查看便签';
  $('read-meta').textContent = card.author.displayName + ' · ' +
    formatDate(card.createdAt) + ' · ' + labels[card.sentiment];
  $('read-content').textContent = card.content;
  const mine = card.author.id === session.user.id;
  $('edit-card').hidden = !mine;
  $('edit-card').disabled = !!draft.busy;
  $('delete-card').hidden = !mine;
  $('delete-card').disabled = !connected || !!draft.busy;
  $('delete-card').textContent = draft.busy ? '正在删除…' : '删除';
  $('close-dialog').disabled = !!draft.busy;
  $('read-like').hidden = mine;
  $('read-like').disabled = !connected || pendingLikes.has(card.id);
  $('read-like').textContent = card.likedByMe ? '♥ 取消点赞' : '♡ 点赞';
  $('read-like').setAttribute('aria-pressed', card.likedByMe);
}

function openEditor(context, screen) {
  draft = {...context, busy: false};
  $('dialog-title').textContent = draft.kind === 'new' ? '新建便签' : '编辑便签';
  $('read-panel').hidden = true;
  editor.hidden = false;
  $('editor-error').hidden = $('editor-latest').hidden = true;
  input.value = draft.original;
  updateEditor();
  if (!dialog.open) showDialog(screen);
  input.focus();
}

function add(position, screen) {
  if (mode !== 'add' || !board) return;
  openEditor({kind: 'new', original: '', position}, screen);
}

function updateEditor() {
  if (draft.kind === 'read') return;
  const deleted = draft.kind === 'edit' && !board.cards.has(draft.id);
  $('editor-deleted').hidden = !deleted;
  const count = [...input.value.trim()].length;
  $('editor-count').textContent = count + ' / 500';
  $('editor-count').classList.toggle('error', count > 500);
  $('save-card').disabled = deleted || !connected || draft.busy || !count || count > 500;
  $('save-card').textContent = draft.busy ? '正在保存…' :
    draft.kind === 'new' ? '发布便签' : '保存修改';
  input.readOnly = draft.busy;
  $('cancel-edit').disabled = $('close-dialog').disabled = draft.busy;
}

function closeDialog() {
  if (draft?.busy) return;
  if (draft?.kind !== 'read' && input.value !== draft?.original && !confirm('放弃尚未保存的修改？')) return;
  dialog.close();
}

dialog.addEventListener('close', () => {
  draft = null;
  (trigger?.isConnected ? trigger : viewport).focus({preventScroll: true});
});
dialog.addEventListener('cancel', event => { event.preventDefault(); closeDialog(); });
$('close-dialog').addEventListener('click', closeDialog);
$('cancel-edit').addEventListener('click', closeDialog);
input.addEventListener('input', updateEditor);

$('edit-card').addEventListener('click', () => {
  const card = board.cards.get(draft.id);
  openEditor({kind: 'edit', id: card.id, original: card.content, version: card.contentVersion});
});
$('read-like').addEventListener('click', () => toggleLike(draft.id));
$('delete-card').addEventListener('click', async () => {
  const action = draft;
  if (!action || action.kind !== 'read' || $('delete-card').disabled) return;
  if (!confirm('删除这张便签？删除后无法撤销。')) return;
  action.busy = true;
  $('read-error').hidden = true;
  renderRead();
  try {
    const result = await mutate('DELETE', '/api/comments/' + action.id);
    await sync.settled(result.revision);
    if (board.cards.has(action.id)) sync.reconcile();
  } catch (error) {
    if (draft === action) {
      $('read-error').textContent = error.message;
      $('read-error').hidden = false;
    }
    if (error.status === 404) sync.reconcile();
  } finally {
    if (draft === action && dialog.open) {
      action.busy = false;
      renderRead();
    }
  }
});

editor.addEventListener('submit', async event => {
  event.preventDefault();
  if ($('save-card').disabled) return;
  const content = input.value.trim();
  const isNew = draft.kind === 'new';
  const payload = isNew ? {content, ...draft.position} : {content, expectedContentVersion: draft.version};
  const signature = JSON.stringify(payload);
  if (signature !== draft.signature) {
    draft.key = requestKey();
    draft.signature = signature;
  }
  $('editor-error').hidden = true;
  draft.busy = true;
  updateEditor();
  try {
    await mutate(isNew ? 'POST' : 'PATCH',
      isNew ? '/api/comments' : '/api/comments/' + draft.id + '/content', payload, draft.key);
    dialog.close();
  } catch (error) {
    $('editor-error').textContent = error.message;
    $('editor-error').hidden = false;
    if (error.details?.contentVersion !== undefined) {
      draft.version = error.details.contentVersion;
      $('editor-latest').textContent = '最新保存版本：' + error.details.content;
      $('editor-latest').hidden = false;
    }
  } finally {
    if (draft) {
      draft.busy = false;
      updateEditor();
    }
  }
});

async function toggleLike(id) {
  const card = board?.cards.get(id);
  if (!card || card.author.id === session.user.id || !connected || pendingLikes.has(id)) return;
  const target = !card.likedByMe;
  pendingLikes.set(id, target);
  render();
  try {
    const result = await mutate('PUT', '/api/comments/' + id + '/like', {liked: target});
    await sync.settled(result.revision);
  } catch (error) {
    notice(error.message);
  } finally {
    pendingLikes.delete(id);
    render();
  }
}

async function move(card, position, clearPreview) {
  pendingMoves.add(card.id);
  render();
  try {
    const result = await mutate('PATCH', '/api/comments/' + card.id + '/position',
      {...position, expectedPositionVersion: card.positionVersion});
    await sync.settled(result.revision);
  } catch (error) {
    notice(error.message);
  } finally {
    clearPreview();
    pendingMoves.delete(card.id);
    render();
  }
}

const navigation = canvas(viewport, surface, {
  card: id => board?.cards.get(id), add, move,
});

for (const [name, button] of Object.entries(tools)) {
  button.addEventListener('click', event => {
    const wasAdd = mode === 'add';
    setMode(name);
    if (name === 'add' && (wasAdd || event.detail === 0)) navigation.center();
  });
}

$('tool-layout').addEventListener('click', async () => {
  const mode = board.layoutMode === 'free' ? 'grouped' : 'free';
  const message = mode === 'grouped' ? '为所有在线成员按情绪整理评论墙？' : '为所有在线成员恢复自由布局？';
  if (!confirm(message)) return;
  layoutPending = true;
  render();
  try {
    const result = await mutate('PUT', '/api/board/layout', {mode, expectedLayoutVersion: board.layoutVersion});
    await sync.settled(result.revision);
  } catch (error) {
    notice(error.message);
  } finally {
    layoutPending = false;
    render();
  }
});

$('account').addEventListener('click', () => {
  menu.hidden = !menu.hidden;
  $('account').setAttribute('aria-expanded', String(!menu.hidden));
});
$('logout').addEventListener('click', async () => {
  try {
    await api('/api/session', {method: 'DELETE', csrf: session.csrfToken});
    expired();
  } catch (error) {
    if (error.status === 401) expired();
    else notice(error.message);
  }
});

async function start() {
  try {
    session = await api('/api/session');
    $('account').append(avatar(session.user));
    $('account-name').textContent = session.user.displayName;
    sync = new BoardSync({
      onBoard(current) {
        const layoutChanged = surface.dataset.layout !== current.layoutMode;
        if (layoutChanged) {
          navigation.cancel();
          viewport.scrollTo(0, 0);
        }
        board = current;
        surface.dataset.layout = current.layoutMode;
        if (layoutChanged && current.layoutMode === 'grouped' && mode === 'move') setMode('add');
        render();
      },
      onStatus(ready) {
        connected = ready;
        if (!ready) navigation.cancel();
        render();
      },
      onPresence(users) {
        $('member-count').textContent = users.length;
        renderPresence($('members'), users);
      },
      onExpired: expired,
    });
  } catch (error) {
    if (error.status === 401) expired();
    else { notice(error.message); setTimeout(start, 1500); }
  }
}
start();
