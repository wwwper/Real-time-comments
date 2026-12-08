import {categories, labels, sortedCards} from './cards.js';

export class Layout {
  constructor(surface) {
    this.surface = surface;
    this.groups = new Map(categories.map(kind => {
      const region = document.createElement('section');
      region.className = 'group';
      region.dataset.kind = kind;
      const title = document.createElement('h2');
      title.className = 'group-title';
      title.textContent = labels[kind];
      const list = document.createElement('div');
      list.className = 'group-cards';
      const empty = document.createElement('p');
      empty.className = 'group-empty';
      empty.textContent = '暂无' + labels[kind] + '评论';
      region.append(title, list, empty);
      return [kind, {region, list, empty}];
    }));
  }

  render(cards, views, grouped) {
    const focused = document.activeElement;
    const ordered = sortedCards(cards);
    if (grouped) {
      for (const [kind, group] of this.groups) {
        if (group.region.parentNode !== this.surface) this.surface.append(group.region);
        const matching = ordered.filter(card => card.sentiment === kind);
        arrange(group.list, matching, views);
        group.empty.hidden = matching.length > 0;
      }
    } else {
      arrange(this.surface, ordered, views);
      for (const {region} of this.groups.values()) region.remove();
    }
    if (focused?.isConnected && document.activeElement !== focused) focused.focus({preventScroll: true});
  }
}

function arrange(parent, cards, views) {
  let slot = parent.firstElementChild;
  for (const card of cards) {
    const node = views.get(card.id).node;
    if (node !== slot) parent.insertBefore(node, slot);
    slot = node.nextElementSibling;
  }
}
