import {api} from './api.js';
import {Board} from './state.js';

const SNAPSHOT_RETRY = 300;
const CONNECTION_LIMIT = 18000;
const MAX_BUFFER = 512;

export class BoardSync {
  constructor(callbacks) {
    this.callbacks = callbacks;
    this.events = new Map();
    this.retry = 0;
    this.changes = new EventTarget();
    window.addEventListener('offline', () => this.socket?.close());
    window.addEventListener('online', () => {
      this.retry = 0;
      if (!this.socket) this.reconnect(0);
    });
    this.connect();
  }

  state(ready) {
    this.ready = ready;
    this.callbacks.onStatus(ready);
  }

  connect() {
    if (this.socket || this.stopped) return;
    const url = new URL('/ws/board', location.href);
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = this.socket = new WebSocket(url);
    this.events.clear();
    this.head = 0;
    this.subscribed = false;
    this.state(false);
    this.watch(socket);
    socket.onmessage = ({data}) => {
      if (socket !== this.socket) return;
      this.watch(socket);
      const message = JSON.parse(data);
      if (message.type === 'session.expired') this.expire();
      else if (message.type === 'board.subscribed') {
        this.boardId = message.boardId;
        this.subscribed = true;
        this.reconcile();
      } else if (message.type === 'presence.changed') this.callbacks.onPresence(message.users);
      else if (message.type === 'board.head') {
        this.head = Math.max(this.head, message.revision);
        this.checkHead();
      } else if (message.boardId === this.boardId) this.receive(message);
    };
    socket.onclose = async event => {
      if (socket !== this.socket) return;
      this.socket = null;
      this.subscribed = false;
      this.fetching?.abort();
      this.fetching = null;
      clearTimeout(this.recovery);
      clearTimeout(this.watchdog);
      this.state(false);
      if (this.stopped) return;
      if (event.code === 4401) return this.expire();
      try {
        await api('/api/session', {signal: AbortSignal.timeout(1400)});
      } catch (error) {
        if (error.status === 401) return this.expire();
      }
      if (!this.socket) this.reconnect();
    };
  }

  reconnect(delay) {
    clearTimeout(this.connectionTimer);
    if (this.stopped) return;
    const backoff = Math.min(1300, 200 * 2 ** this.retry++);
    this.connectionTimer = setTimeout(() => this.connect(), delay ?? backoff * (0.85 + Math.random() * 0.3));
  }

  watch(socket) {
    clearTimeout(this.watchdog);
    this.watchdog = setTimeout(() => socket.close(), CONNECTION_LIMIT);
  }

  expire() {
    this.stopped = true;
    this.socket?.close();
    this.fetching?.abort();
    clearTimeout(this.connectionTimer);
    clearTimeout(this.recovery);
    this.callbacks.onExpired();
  }

  receive(event) {
    if (this.board && event.revision <= this.board.revision) return;
    this.events.set(event.revision, event);
    if (this.events.size > MAX_BUFFER) {
      this.events.clear();
      this.overflow = true;
      this.reconcile();
    } else if (!this.fetching && this.ready) {
      if (this.consume()) this.publish();
      else this.reconcile();
    }
  }

  consume() {
    for (const revision of this.events.keys()) {
      if (revision <= this.board.revision) this.events.delete(revision);
    }
    while (this.events.size) {
      const revision = this.board.revision + 1;
      const event = this.events.get(revision);
      if (!event || !this.board.apply(event)) return false;
      this.events.delete(revision);
    }
    return true;
  }

  publish() {
    this.callbacks.onBoard(this.board);
    this.changes.dispatchEvent(new Event('revision'));
  }

  checkHead() {
    if (!this.ready || this.board.revision >= this.head) return;
    clearTimeout(this.headTimer);
    this.headTimer = setTimeout(() => {
      if (this.ready && this.board.revision < this.head) this.reconcile();
    }, 220);
  }

  async reconcile() {
    if (!this.subscribed || this.fetching) return;
    clearTimeout(this.recovery);
    this.state(false);
    const controller = new AbortController();
    this.fetching = controller;
    this.overflow = false;
    try {
      const snapshot = await api('/api/board', {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4500)]),
      });
      if (this.fetching !== controller) return;
      this.board = new Board(snapshot);
      const complete = this.consume() && !this.overflow;
      this.publish();
      if (complete) {
        this.retry = 0;
        this.state(true);
        this.checkHead();
      } else this.scheduleSnapshot();
    } catch (error) {
      if (this.fetching !== controller) return;
      if (error.status === 401) this.expire();
      else this.scheduleSnapshot();
    } finally {
      if (this.fetching === controller) this.fetching = null;
    }
  }

  scheduleSnapshot() {
    this.recovery = setTimeout(() => this.reconcile(), SNAPSHOT_RETRY);
  }

  settled(revision) {
    if ((this.board?.revision ?? -1) >= revision) return Promise.resolve();
    return new Promise(resolve => {
      const finish = () => {
        clearTimeout(timeout);
        this.changes.removeEventListener('revision', check);
        resolve();
      };
      const check = () => { if (this.board.revision >= revision) finish(); };
      const timeout = setTimeout(finish, 1400);
      this.changes.addEventListener('revision', check);
    });
  }
}
