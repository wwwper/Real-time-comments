const CARD_WIDTH = 248;
const CARD_HEIGHT = 164;
const SIDE = 4096;

export function clampPoint(x, y) {
  return {
    x: Math.min(SIDE - CARD_WIDTH, Math.max(0, Math.round(x))),
    y: Math.min(SIDE - CARD_HEIGHT, Math.max(0, Math.round(y))),
  };
}

export function canvas(viewport, surface, callbacks) {
  let gesture;
  let keyboard;
  let space = false;
  let suppressClick = false;

  function point(clientX, clientY) {
    const rect = surface.getBoundingClientRect();
    return {
      x: ((clientX - rect.left) * surface.offsetWidth) / rect.width,
      y: ((clientY - rect.top) * surface.offsetHeight) / rect.height,
    };
  }

  function preview(movement, target) {
    movement.target = target;
    movement.node.style.setProperty('--preview-x', target.x + 'px');
    movement.node.style.setProperty('--preview-y', target.y + 'px');
  }

  function clear(movement) {
    movement?.node?.style.removeProperty('--preview-x');
    movement?.node?.style.removeProperty('--preview-y');
  }

  function cancel() {
    clear(gesture);
    clear(keyboard);
    gesture = keyboard = null;
    viewport.classList.remove('is-panning');
  }

  viewport.addEventListener('pointerdown', event => {
    if (!event.isPrimary || (event.button !== 0 && event.button !== 1)) return;
    const node = event.target.closest('.card');
    if (event.target.closest('.card-like')) return;
    const card = node && callbacks.card(Number(node.dataset.id));
    const down = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
    if (!space && event.button === 0 && card && node.dataset.draggable === 'true') {
      cancel();
      gesture = {...down, node, card, origin: point(down.x, down.y), type: 'move'};
    } else if (space || event.button === 1 || !card && event.target.closest('.surface') &&
               !event.target.closest('.group-title')) {
      gesture = {...down, type: 'blank', pan: space || event.button === 1 || event.pointerType === 'touch',
        add: !space && event.button === 0, left: viewport.scrollLeft, top: viewport.scrollTop};
    }
  });

  viewport.addEventListener('pointermove', event => {
    if (!gesture || event.pointerId !== gesture.id) return;
    const dx = event.clientX - gesture.x;
    const dy = event.clientY - gesture.y;
    if (!gesture.moved && Math.hypot(dx, dy) < 5) return;
    if (!gesture.moved) {
      gesture.moved = true;
      viewport.setPointerCapture(event.pointerId);
    }
    if (gesture.type === 'move') {
      const current = point(event.clientX, event.clientY);
      preview(gesture, clampPoint(gesture.card.x + current.x - gesture.origin.x,
        gesture.card.y + current.y - gesture.origin.y));
    } else if (gesture.pan) {
      viewport.classList.add('is-panning');
      viewport.scrollLeft = gesture.left - dx;
      viewport.scrollTop = gesture.top - dy;
    }
  });

  viewport.addEventListener('pointerup', event => {
    if (!gesture || event.pointerId !== gesture.id) return;
    const completed = gesture;
    gesture = null;
    viewport.classList.remove('is-panning');
    if (completed.moved) {
      suppressClick = true;
      setTimeout(() => { suppressClick = false; }, 0);
      if (completed.type === 'move' && completed.target) {
        callbacks.move(completed.card, completed.target, () => clear(completed));
      }
      return;
    }
    if (completed.type === 'blank' && completed.add && viewport.contains(event.target) &&
        !event.target.closest('.card, .group-title')) {
      const location = point(event.clientX, event.clientY);
      callbacks.add(clampPoint(location.x, location.y), {x: event.clientX, y: event.clientY});
    }
  });
  viewport.addEventListener('pointercancel', cancel);
  viewport.addEventListener('lostpointercapture', event => {
    if (event.target === viewport && gesture?.id === event.pointerId) cancel();
  });
  viewport.addEventListener('click', event => {
    if (suppressClick) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  viewport.addEventListener('keydown', event => {
    const node = event.target.closest('.card[data-draggable="true"]');
    if (!node || !event.target.matches('.card-content')) return;
    const steps = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
    const step = steps[event.key];
    if (step) {
      event.preventDefault();
      if (!keyboard || keyboard.node !== node) {
        clear(keyboard);
        const card = callbacks.card(Number(node.dataset.id));
        keyboard = {node, card, target: {x: card.x, y: card.y}};
      }
      const distance = event.shiftKey ? 4 : 16;
      preview(keyboard, clampPoint(keyboard.target.x + distance * step[0],
        keyboard.target.y + distance * step[1]));
    } else if (keyboard && (event.key === 'Enter' || event.key === 'Escape')) {
      event.preventDefault();
      const completed = keyboard;
      keyboard = null;
      if (event.key === 'Enter') callbacks.move(completed.card, completed.target, () => clear(completed));
      else clear(completed);
    }
  });

  viewport.addEventListener('focusout', () => {
    clear(keyboard);
    keyboard = null;
  });
  window.addEventListener('keydown', event => {
    if (event.code === 'Space' && !event.target.closest('input, textarea, button, summary, dialog')) {
      event.preventDefault();
      space = true;
    } else if (event.key === 'Escape') cancel();
  });
  window.addEventListener('keyup', event => { if (event.code === 'Space') space = false; });
  window.addEventListener('blur', () => { space = false; cancel(); });

  return {
    cancel,
    removeCard(id) {
      if (gesture?.card?.id === id || keyboard?.card.id === id) cancel();
    },
    center() {
      const rect = viewport.getBoundingClientRect();
      const screen = {x: rect.left + rect.width / 2, y: rect.top + rect.height / 2};
      const location = point(screen.x, screen.y);
      callbacks.add(clampPoint(location.x, location.y), screen);
    },
  };
}
