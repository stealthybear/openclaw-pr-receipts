// Records what a person sees in the Control UI, painted frame by painted frame. Injected before the page's
// own scripts; sends JSON lines to window.__uxSink. It only reads the page. analyze.py turns the lines into
// findings. Line shapes ("t" is epoch ms):
//   ["f", t, scroll, changed, gone]  one frame that differs from the last
//        scroll  {region: [scrollTop, scrollHeight, clientHeight, top]} for regions whose scroll state changed
//        changed [id, region, x, y, w, h, opacity, op, text]  op "=": new text, "+": text grew, "": same
//        gone    [id, 1 if it still exists but is scrolled or clipped out of view]
//   ["in", t, type, detail]   a real user input   ["foc", t, what]   focus is now here
//   ["sel", t, chars]         selected text length in the page      ["url", t, path]
//   ["gap", t, ms]            no frame for this long ["key", t, ms]  keystroke to paint
//   ["ls", t, score, [[what, dx, dy]]]  the browser's own layout-shift entry, when no input caused it
(() => {
  if (window.top !== window || window.__uxRec) return;
  window.__uxRec = true;

  // The one place that knows the page's structure. First match wins, innermost ancestor first.
  const REGIONS = [
    ['thread', '.chat-thread'],
    ['composer', '.chat-footer'],
    ['header', '.sidebar-region__header'],
    ['panel', '.sidebar-region__panel, .chat-split-container ~ *'],
    ['sidebar', 'aside.sidebar'],
  ];
  // Things without text that still catch the eye. Reported as text "‹name›".
  const MARKS =
    'img, video, canvas, iframe, [class*=spinner], [class*=skeleton], [class*=shimmer], [class*=reading-indicator], ' +
    '[class*=working], [class*=loading], [class*=typing], .chat-avatar, .chat-scroll-to-bottom';

  const now = () => performance.timeOrigin + performance.now();
  const r1 = (n) => Math.round(n);
  let lines = [];
  const emit = (...line) => lines.push(JSON.stringify(line));
  const flush = () => {
    if (!lines.length || !window.__uxSink) return;
    window.__uxSink(lines.join('\n'));
    lines = [];
  };

  const describe = (el) => {
    if (!el || !el.tagName) return '';
    const name = el.getAttribute?.('aria-label') || el.getAttribute?.('placeholder') || '';
    const cls =
      typeof el.className === 'string'
        ? el.className.trim().split(/\s+/).slice(0, 2).join('.')
        : '';
    return (
      el.tagName.toLowerCase() + (cls ? '.' + cls : '') + (name ? ` "${name.slice(0, 40)}"` : '')
    );
  };

  const ids = new WeakMap();
  let nextId = 1;
  const idOf = (el) => ids.get(el) ?? (ids.set(el, nextId), nextId++);
  const inline = new WeakMap();
  const blockOf = (el) => {
    while (el.parentElement) {
      let isInline = inline.get(el);
      if (isInline === undefined)
        inline.set(el, (isInline = /^(inline|contents)$/.test(getComputedStyle(el).display)));
      if (!isInline) break;
      el = el.parentElement;
    }
    return el;
  };

  const last = new Map(); // id -> [region, x, y, w, h, opacity, text]
  const elements = new Map(); // id -> element, for what is in "last"
  const lastScroll = {};
  let lastFocus,
    lastSelection,
    lastPath,
    lastT = 0;

  function sample() {
    const t = now();
    if (lastT && t - lastT > 60 && document.visibilityState === 'visible')
      emit('gap', r1(t), r1(t - lastT));
    lastT = t;

    const roots = REGIONS.map(([name, css]) => [name, document.querySelectorAll(css)]);
    const regionCache = new Map();
    const regionOf = (el) => {
      if (!el || el === document.body) return null;
      if (regionCache.has(el)) return regionCache.get(el);
      let found = null;
      for (const [name, els] of roots)
        for (const root of els) if (root === el) found ??= [name, root];
      found ??= regionOf(el.parentElement ?? el.getRootNode().host);
      regionCache.set(el, found);
      return found;
    };
    const opacityCache = new Map();
    const opacityOf = (el) => {
      if (!el || el === document.documentElement) return 1;
      let o = opacityCache.get(el);
      if (o === undefined) {
        o =
          Number(getComputedStyle(el).opacity) *
          opacityOf(el.parentElement ?? el.getRootNode().host);
        opacityCache.set(el, o);
      }
      return o;
    };

    // Text per block, plus the marks.
    const texts = new Map();
    const visit = (node) => {
      for (let c = node.firstChild; c; c = c.nextSibling) {
        if (c.nodeType === 3) {
          if (!/\S/.test(c.data)) continue;
          const block = blockOf(c.parentElement ?? node.host);
          texts.set(block, (texts.get(block) ?? '') + c.data);
        } else if (
          c.nodeType === 1 &&
          !/^(script|style|noscript|svg|textarea|select)$/i.test(c.tagName)
        ) {
          if (c.shadowRoot) visit(c.shadowRoot);
          if (c.matches(MARKS)) {
            const cls = typeof c.className === 'string' ? c.className.split(/\s+/)[0] : '';
            texts.set(c, `‹${cls || c.tagName.toLowerCase()}›` + (texts.get(c) ?? ''));
          }
          visit(c);
        } else if (c.nodeType === 1 && c.tagName === 'TEXTAREA') texts.set(c, `‹input›${c.value}`);
      }
    };
    visit(document.body);

    const seen = new Set();
    const changed = [];
    for (const [el, raw] of texts) {
      if (!el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
      const box = el.getBoundingClientRect();
      if (box.width < 2 || box.height < 2) continue;
      const home = regionOf(el);
      const clip = home?.[1].getBoundingClientRect() ?? {
        left: 0,
        top: 0,
        right: innerWidth,
        bottom: innerHeight,
      };
      const h = Math.min(box.bottom, clip.bottom, innerHeight) - Math.max(box.top, clip.top, 0);
      const w = Math.min(box.right, clip.right, innerWidth) - Math.max(box.left, clip.left, 0);
      if (h < 3 || w < 3) continue;
      const opacity = Math.round(opacityOf(el) * 10) / 10;
      if (opacity < 0.1) continue;
      const id = idOf(el);
      seen.add(id);
      const text = raw.replace(/\s+/g, ' ').trim();
      const is = [
        home?.[0] ?? 'page',
        r1(box.x),
        r1(box.y),
        r1(box.width),
        r1(box.height),
        opacity,
        text,
      ];
      const was = last.get(id);
      if (was && is.every((v, i) => v === was[i])) continue;
      const op = !was || !text.startsWith(was[6]) ? '=' : text === was[6] ? '' : '+';
      changed.push([
        id,
        ...is.slice(0, 6),
        op,
        op === '+' ? text.slice(was[6].length) : op ? text : '',
      ]);
      last.set(id, is);
      elements.set(id, el);
    }
    const gone = [];
    for (const id of last.keys()) {
      if (seen.has(id)) continue;
      const el = elements.get(id);
      const there =
        texts.has(el) && el.checkVisibility({ visibilityProperty: true, opacityProperty: true });
      gone.push([id, there && el.getBoundingClientRect().height >= 2 ? 1 : 0]);
      last.delete(id);
      elements.delete(id);
    }

    const scroll = {};
    for (const [name, els] of roots) {
      for (const root of els) {
        if (!root.checkVisibility()) continue;
        const s = [
          r1(root.scrollTop),
          root.scrollHeight,
          root.clientHeight,
          r1(root.getBoundingClientRect().top),
        ];
        if (String(s) !== String(lastScroll[name])) lastScroll[name] = scroll[name] = s;
        break;
      }
    }
    if (changed.length || gone.length || Object.keys(scroll).length)
      emit('f', r1(t), scroll, changed, gone);

    let active = document.activeElement;
    while (active?.shadowRoot?.activeElement) active = active.shadowRoot.activeElement;
    const focus = describe(active);
    if (focus !== lastFocus) emit('foc', r1(t), (lastFocus = focus));
    const selection = String(getSelection() ?? '').length;
    if (selection !== lastSelection) emit('sel', r1(t), (lastSelection = selection));
    if (location.pathname !== lastPath) emit('url', r1(t), (lastPath = location.pathname));
  }

  // After the paint: the state is what is on screen, and reading it costs no extra layout.
  const channel = new MessageChannel();
  channel.port1.onmessage = () => document.body && sample();
  const loop = () => (channel.port2.postMessage(0), requestAnimationFrame(loop));
  requestAnimationFrame(loop);
  setInterval(flush, 250);
  addEventListener('pagehide', flush);

  for (const type of [
    'pointerdown',
    'pointerup',
    'keydown',
    'wheel',
    'touchstart',
    'touchmove',
    'paste',
  ]) {
    addEventListener(
      type,
      (e) => {
        if (!e.isTrusted) return;
        const detail =
          type === 'keydown'
            ? e.key.length > 1 || e.ctrlKey
              ? e.key
              : 'char'
            : type === 'wheel'
              ? r1(e.deltaY)
              : describe(
                  e.target.closest?.('button, a, summary, textarea, input, [role=button]') ??
                    e.target,
                );
        emit('in', r1(now()), type, detail);
      },
      { capture: true, passive: true },
    );
  }
  const observe = (type, fn, opts) => {
    try {
      new PerformanceObserver((list) => list.getEntries().forEach(fn)).observe({
        type,
        buffered: true,
        ...opts,
      });
    } catch {}
  };
  observe('layout-shift', (e) => {
    if (e.hadRecentInput || e.value < 0.002) return;
    const moved = e.sources.map((s) => [
      describe(s.node?.nodeType === 1 ? s.node : s.node?.parentElement),
      r1(s.currentRect.x - s.previousRect.x),
      r1(s.currentRect.y - s.previousRect.y),
    ]);
    emit('ls', r1(performance.timeOrigin + e.startTime), Math.round(e.value * 1000) / 1000, moved);
  });
  observe(
    'event',
    (e) =>
      e.name === 'keydown' && emit('key', r1(performance.timeOrigin + e.startTime), e.duration),
    {
      durationThreshold: 16,
    },
  );
})();
