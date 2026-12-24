/**
 * The demo's pictures, with no server: the built-in sample landscapes (copied
 * beside the demo by vite.demo.config.js) for wallpapers and photo frames, and
 * the demo house's own photographs (frontend/demo/art, its README says where
 * they come from) for the front door's camera, the album covers and the
 * recipes. Nothing is fetched from anywhere else. A cover or a recipe the art
 * folder has no picture for is drawn here from its name.
 */

const SAMPLES = [
  '01-dawn-ridges.jpg', '02-still-lake.jpg', '03-dusk-sea.jpg', '04-night-hills.jpg',
  '05-autumn-valley.jpg', '06-winter-ridge.jpg', '07-desert-dunes.jpg', '08-aurora.jpg',
];

const PALETTES = [
  ['#f4b860', '#c4532d'], ['#86c5da', '#2f5d8a'], ['#c3a6e0', '#5b3f8c'], ['#9fd3a8', '#2e6b4f'],
  ['#f2a1a1', '#8c2f4a'], ['#e8d6a0', '#7a5c2e'], ['#a0c4e8', '#30406b'], ['#f0c27b', '#4b1248'],
];

/** The album and playlist covers in art/covers, by slug (`slug`). */
export const COVERS = [
  'bedtime-stories', 'dinner-party', 'focus', 'harbor-lights', 'homework-focus', 'late-windows', 'low-sun', 'overland',
  'quiet-hours', 'rainy-day', 'road-trip', 'saturday-kitchen', 'siding', 'small-hours', 'small-weather', 'sunday-kitchen',
];
/** The recipes' photographs in art/dishes, by the recipe's slug (meals.js). */
export const DISHES = [
  'apple-crisp', 'buttermilk-pancakes', 'chicken-noodle-soup', 'salmon-rice-bowls', 'sheet-pan-lemon-chicken',
  'tomato-basil-pasta', 'turkey-chili', 'weeknight-veggie-tacos',
];

/** A name as the art folder spells its file: "Sunday Kitchen" -> "sunday-kitchen". */
export function slug(text) {
  return String(text).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

function hash(text) {
  let h = 2166136261;
  for (const ch of String(text)) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return h >>> 0;
}

/** An album cover, drawn: two colors and a few soft shapes from its name. */
export function coverArt(seed) {
  const h = hash(seed);
  const [a, b] = PALETTES[h % PALETTES.length];
  const x = 20 + (h % 60);
  const y = 20 + ((h >> 8) % 60);
  const r = 18 + ((h >> 16) % 22);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="512" height="512">`
    + `<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>`
    + `<rect width="100" height="100" fill="url(#g)"/>`
    + `<circle cx="${x}" cy="${y}" r="${r}" fill="#fff" fill-opacity=".18"/>`
    + `<circle cx="${100 - y}" cy="${100 - x / 2}" r="${r * 1.6}" fill="#000" fill-opacity=".10"/>`
    + `<path d="M0 ${70 + (h % 12)} Q 50 ${50 + (h % 20)} 100 ${72 + ((h >> 4) % 10)} V100 H0Z" fill="#000" fill-opacity=".16"/>`
    + '</svg>';
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

const PLATES = [
  ['#f6d7a7', '#c8763a', '#e8b04a'], ['#cfe3c1', '#4f7d3a', '#d9534f'], ['#f3c9a8', '#b5462e', '#f2d16b'],
  ['#d9e7ee', '#3e6d8a', '#f08a5d'], ['#f1e0c5', '#8c5a2b', '#9cc36b'], ['#efd9e3', '#9b4a6c', '#f4c95d'],
];

/**
 * A recipe's picture (meals.js), painted: a plate on a table from above, with a few
 * shapes of food in the recipe's colors. Made up, like the recipes.
 */
export function dishArt(seed) {
  const h = hash(seed);
  const [table, food, garnish] = PLATES[h % PLATES.length];
  const bits = Array.from({ length: 5 }, (_, i) => {
    const angle = ((h >> (i * 3)) % 360) * (Math.PI / 180) + i * 1.3;
    const r = 10 + ((h >> (i * 2)) % 9);
    return `<circle cx="${(80 + Math.cos(angle) * r).toFixed(1)}" cy="${(50 + Math.sin(angle) * r).toFixed(1)}" r="${5 + ((h >> i) % 5)}" fill="${i % 2 ? garnish : food}"/>`;
  }).join('');
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 100" width="960" height="600">'
    + `<rect width="160" height="100" fill="${table}"/>`
    + '<rect width="160" height="100" fill="#000" fill-opacity=".06"/>'
    + '<ellipse cx="82" cy="53" rx="38" ry="38" fill="#000" fill-opacity=".12"/>'
    + '<circle cx="80" cy="50" r="38" fill="#fbfaf7"/><circle cx="80" cy="50" r="29" fill="#f1eee8"/>'
    + bits
    + '<rect x="128" y="18" width="4" height="64" rx="2" fill="#b9b4ab"/><rect x="138" y="18" width="5" height="64" rx="2.5" fill="#b9b4ab"/>'
    + '</svg>';
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

/** A plain picture for anything else a screen asks the server to draw. */
const BLANK = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9" width="1600" height="900">'
  + '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b4a5c"/><stop offset="1" stop-color="#1c232c"/></linearGradient></defs>'
  + '<rect width="16" height="9" fill="url(#g)"/></svg>',
)}`;

/**
 * The made-up front door camera (events.js, the doorbell): a porch in the
 * afternoon, a parcel being dropped off. `still` is its snapshot, `live` the
 * same few seconds as a moving picture (an animated WebP, so the camera's
 * MJPEG <img> plays it). Generated, not filmed: no real door, no real person.
 */
export const DOOR = { still: 'art/door.webp', live: 'art/door-live.webp' };

/**
 * Where a picture the app asked the server for really comes from in the demo,
 * or null when the URL is not the server's. `root` is the demo's own folder
 * (where pictures/ is).
 */
export function pictureFor(url, root) {
  const path = url.pathname;
  const sample = path.match(/\/(?:wallpapers|tv-hub)\/img\/b\/([^/?]+)$/);
  if (sample && SAMPLES.includes(sample[1])) return `${root}/pictures/${sample[1]}`;
  const camera = path.match(/\/api\/(?:frigate|ha-camera)\/(snapshot|mjpeg)\//);
  if (camera) return `${root}/${camera[1] === 'mjpeg' ? DOOR.live : DOOR.still}`;
  const dish = path.match(/\/api\/mealie\/image\/([^/?]+)$/);
  if (dish) {
    const name = decodeURIComponent(dish[1]);
    return DISHES.includes(name) ? `${root}/art/dishes/${name}.webp` : dishArt(name);
  }
  if (/\/api\/ha\/picture$/.test(path)) {
    const album = (url.searchParams.get('v') ?? '').match(/\/media_player_proxy\/cover\/([^/?]+)\.\w+$/);
    if (album) {
      const seed = decodeURIComponent(album[1]);
      return COVERS.includes(slug(seed)) ? `${root}/art/covers/${slug(seed)}.webp` : coverArt(seed);
    }
  }
  if (/\/api\/media\/cover$/.test(path)) {
    const inner = url.searchParams.get('url') ?? path;
    const seed = decodeURIComponent(inner.split('/').pop() ?? inner).replace(/\.\w+$/, '');
    return COVERS.includes(slug(seed)) ? `${root}/art/covers/${slug(seed)}.webp` : coverArt(seed);
  }
  if (/\/api\/(photos|wallpapers|tv-hub)\//.test(path)) {
    return `${root}/pictures/${SAMPLES[hash(path) % SAMPLES.length]}`;
  }
  return BLANK;
}

export { SAMPLES };
