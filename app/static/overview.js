import {categories, labels} from './cards.js';

export function percentages(stats) {
  if (!stats.total) return categories.map(() => 0);
  const whole = categories.map(kind => Math.floor(stats[kind] * 100 / stats.total));
  const priority = categories.map((kind, index) => ({
    index,
    remainder: (stats[kind] * 100) % stats.total,
  })).sort((a, b) => b.remainder - a.remainder || a.index - b.index);
  const missing = 100 - whole.reduce((sum, share) => sum + share, 0);
  for (const {index} of priority.slice(0, missing)) whole[index]++;
  return whole;
}

export function renderOverview(segments, breakdown, stats) {
  const shares = percentages(stats);
  segments.replaceChildren();
  breakdown.replaceChildren();
  if (!stats.total) {
    const empty = document.createElement('span');
    empty.className = 'overview-empty';
    empty.textContent = '暂无评论';
    segments.append(empty);
  }
  for (const [index, kind] of categories.entries()) {
    const percent = shares[index];
    if (percent) {
      const bar = document.createElement('span');
      bar.dataset.kind = kind;
      bar.style.setProperty('--share', percent);
      bar.title = labels[kind] + ' ' + percent + '%';
      if (percent >= 18) bar.textContent = labels[kind] + ' ' + percent + '%';
      bar.setAttribute('aria-hidden', 'true');
      segments.append(bar);
    }
    const line = document.createElement('div');
    const name = document.createElement('span');
    const count = document.createElement('strong');
    line.dataset.kind = kind;
    name.textContent = labels[kind];
    count.textContent = stats[kind] + ' 条 · ' + percent + '%';
    line.append(name, count);
    breakdown.append(line);
  }
}
