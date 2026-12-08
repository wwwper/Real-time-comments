export class Board {
  constructor(snapshot) {
    Object.assign(this, snapshot);
    this.cards = new Map(snapshot.cards.map(card => [card.id, card]));
  }

  apply(event) {
    const payload = event.payload;
    switch (event.type) {
      case 'card.created':
        this.cards.set(payload.card.id, payload.card);
        break;
      case 'card.deleted':
        this.cards.delete(payload.cardId);
        break;
      case 'card.content.changed':
      case 'card.position.changed':
      case 'card.like.changed': {
        const card = this.cards.get(payload.cardId);
        if (!card) return false;
        const {cardId, stats, ...patch} = payload;
        this.cards.set(cardId, {...card, ...patch});
        break;
      }
      case 'board.layout.changed':
        this.layoutMode = payload.mode;
        this.layoutVersion = payload.layoutVersion;
        break;
      default:
        return false;
    }
    if (payload.stats) this.stats = payload.stats;
    this.revision = event.revision;
    this.updatedAt = event.occurredAt;
    return true;
  }
}
