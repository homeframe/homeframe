// Places the screens in the store picture's stage (tools/media/store.py):
// measured after the words are set, so the screens take what room is left.
// A screen is { src, aspect (width / height), kind }; the kind picks its bezel
// and corners: a phone is rounder than a tablet, a wall panel or a TV is thin.
window.placeScreens = (spec) => {
  const stage = document.querySelector('.stage') ?? document.body;
  const box = stage.getBoundingClientRect();
  const W = box.width;
  const H = box.height;
  const LOOK = {
    phone: { bezel: 0.034, radius: 0.115 },
    tablet: { bezel: 0.028, radius: 0.034 },
    wall: { bezel: 0.014, radius: 0.01 },
    tv: { bezel: 0.009, radius: 0.005 },
  };

  const put = (item, left, top, width) => {
    const look = LOOK[item.kind];
    const bezel = Math.round(width * look.bezel);
    const el = document.createElement('div');
    el.className = 'device';
    el.style.cssText = `left:${left - bezel}px;top:${top}px;width:${width + 2 * bezel}px;` +
      `height:${width / item.aspect + 2 * bezel}px;--bezel:${bezel}px;--radius:${width * look.radius}px`;
    const img = document.createElement('img');
    img.src = item.src;
    img.alt = '';
    el.append(img);
    stage.append(el);
  };

  // The bezel's share of a screen's width, both sides.
  const rim = (item) => 2 * LOOK[item.kind].bezel;

  if (spec.mode === 'single') {
    const [item] = spec.items;
    const maxW = W * (spec.maxWidth ?? 0.9);
    const width = Math.floor(Math.min(maxW / (1 + rim(item)), H / (1 / item.aspect + rim(item))));
    put(item, (W - width) / 2, 0, width);
  } else if (spec.mode === 'all') {
    // Every screen: the wall panel behind, a tablet and a phone in front of it.
    const [wall, tablet, phone] = spec.items;
    const portrait = H > W * 0.9;
    if (portrait) {
      // The wall across the top; the tablet and the phone stand in front of
      // its lower edge, side by side, the group a little above the middle of the room there is.
      let k = 1;
      const shape = () => {
        const ww = W * 0.96 * k;
        const tw = W * 0.5 * k;
        const pw = W * 0.36 * k;
        const below = (ww / wall.aspect) * 0.8;
        const tall = Math.max(below + tw / tablet.aspect + W * 0.06 * k, below + pw / phone.aspect);
        return { ww, tw, pw, below, tall };
      };
      // Smaller all together when the room is short (a 3:4 tablet picture).
      const first = shape();
      if (first.tall > H) k = H / first.tall;
      const { ww, tw, pw, below, tall } = shape();
      const top = Math.max(0, (H - tall) * 0.3);
      const side = (W - ww) / 2;
      put(wall, side, top, ww);
      put(tablet, side + W * 0.03 * k, top + below + W * 0.06 * k, tw);
      put(phone, W - side - W * 0.03 * k - pw, top + below, pw);
    } else {
      const ww = Math.min(W * 0.72, (H * 0.86) * wall.aspect);
      const left = (W - ww) / 2 - W * 0.06;
      put(wall, left, 0, ww);
      const th = H * 0.62;
      const tw = th * tablet.aspect;
      put(tablet, left - tw * 0.28, H - th - H * 0.02, tw);
      const ph = H * 0.86;
      const pw = ph * phone.aspect;
      put(phone, left + ww - pw * 0.55, H - ph - H * 0.02, pw);
    }
  } else if (spec.mode === 'box') {
    // A fixed place (the feature graphic): left, top and width in the picture's pixels.
    const [item] = spec.items;
    put(item, spec.left, spec.top, spec.width);
  }
};
