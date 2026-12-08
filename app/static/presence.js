import {avatar} from './cards.js';

export function renderPresence(list, users) {
  const existing = new Map([...list.children].map(item => [Number(item.dataset.user), item]));
  const ids = new Set(users.map(user => user.id));
  for (const [id, item] of existing) if (!ids.has(id)) item.remove();
  for (const user of users) {
    if (existing.has(user.id)) continue;
    const item = document.createElement('li');
    item.dataset.user = user.id;
    const profile = document.createElement('button');
    profile.type = 'button';
    profile.className = 'avatar-button member-avatar';
    profile.setAttribute('aria-label', user.displayName + '，在线');
    profile.title = user.displayName;
    const name = document.createElement('span');
    name.className = 'member-name';
    name.textContent = user.displayName;
    profile.append(avatar(user), name);
    item.append(profile);
    list.append(item);
  }
}
