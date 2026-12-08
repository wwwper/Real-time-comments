export const categories = ['positive', 'neutral', 'negative'];
export const labels = {positive: '正面', neutral: '中性', negative: '负面'};
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
});

export function avatar(user) {
  const badge = document.createElement('span');
  badge.className = 'avatar';
  badge.textContent = [...user.displayName][0] || '·';
  badge.style.setProperty('--avatar-hue', (user.id * 67 + 190) % 360);
  if (user.avatarUrl?.startsWith('/static/avatars/')) {
    const image = document.createElement('img');
    image.src = user.avatarUrl;
    image.alt = '';
    image.addEventListener('error', () => image.remove(), {once: true});
    badge.append(image);
  }
  return badge;
}

export function formatDate(value) {
  return dateFormat.format(new Date(value));
}

export function sortedCards(cards) {
  return [...cards].sort((a, b) => {
    if (a.createdAt === b.createdAt) return a.id - b.id;
    return a.createdAt < b.createdAt ? -1 : 1;
  });
}

function element(tag, className) {
  const node = document.createElement(tag);
  node.className = className;
  return node;
}

export function createCard(card, callbacks) {
  const node = element('article', 'card');
  node.dataset.id = card.id;
  const open = element('button', 'card-content');
  open.type = 'button';
  open.addEventListener('click', () => callbacks.open(card.id));
  const footer = element('div', 'card-footer');
  const author = element('span', 'card-author');
  const name = element('strong', 'card-name');
  name.textContent = card.author.displayName;
  const time = element('time', 'card-time');
  time.dateTime = card.createdAt;
  time.textContent = formatDate(card.createdAt);
  author.append(name, time);
  const like = element('button', 'card-like');
  like.type = 'button';
  like.addEventListener('click', () => callbacks.like(card.id));
  const sentiment = element('span', 'card-category');
  footer.append(avatar(card.author), author, like);
  node.append(sentiment, open, footer);
  return {node, open, like, sentiment};
}

export function paintCard(view, card, {mine, movable, connected, pending, layout}) {
  const {node, open, like, sentiment} = view;
  node.dataset.sentiment = card.sentiment;
  node.dataset.draggable = String(movable);
  node.dataset.x = card.x;
  node.dataset.y = card.y;
  node.style.setProperty('--x', card.x + 'px');
  node.style.setProperty('--y', card.y + 'px');
  node.style.setProperty('--tilt', ((card.id * 17 % 11) - 5) * 0.7 + 'deg');
  if (layout === 'grouped') {
    node.style.removeProperty('--preview-x');
    node.style.removeProperty('--preview-y');
  }
  if (open.textContent !== card.content) open.textContent = card.content;
  open.setAttribute('aria-label', card.content);
  if (movable) open.setAttribute('aria-description', '用方向键移动便签，Enter 提交，Esc 取消。');
  else open.removeAttribute('aria-description');
  sentiment.textContent = labels[card.sentiment];
  like.textContent = (card.likedByMe ? '♥' : '♡') + ' ' + card.likeCount;
  like.disabled = mine || !connected || pending;
  like.setAttribute('aria-pressed', card.likedByMe);
  like.setAttribute('aria-label', mine ? card.likeCount + ' 个赞' :
    (card.likedByMe ? '取消点赞，' : '点赞，') + card.likeCount + ' 个赞');
}
