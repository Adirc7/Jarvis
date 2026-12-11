"""The base map under the news and weather maps: tiles that need no account or key.

CARTO's dark tiles, used at first, began answering "API KEY REQUIRED" (30 Oct).
Now: OpenStreetMap's tiles, darkened in the browser to match Jarvis's look;
if those don't load (no network, or OpenStreetMap's usage limits), Esri's
street map, darkened the same way. Streets and satellite imagery are a click
away (the layer button, top right). Both ask only for the credit shown.

Light or dark follows Jarvis's window (6 Dec): it keeps the choice in
localStorage "jarvisTheme", and the map pages have the same address, so they
read it before drawing (HEAD, in each page's <head>), start on the plain
streets in light, and switch when the window does (a "storage" event).
"""

# Set before anything is drawn, so a light page never flashes dark.
HEAD = ('<script>try { document.documentElement.dataset.theme = '
        'localStorage.getItem("jarvisTheme") === "light" ? "light" : "dark"; } catch (e) {}</script>')

CSS = (".dark-tiles { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9) saturate(0.6); }\n"
       ".leaflet-control-layers { background:#091522; color:#eaf5ff; border:1px solid #12314a; }\n"
       "main.full { grid-template-columns:minmax(0,1fr) 0 !important; } main.full > aside { display:none; }\n"
       ".panelHide { float:right; margin:0 0 6px 8px; font-size:12px; padding:3px 8px; background:#0f2639; "
       "color:#eaf5ff; border:1px solid #1c4766; border-radius:6px; cursor:pointer; }\n"
       ".panelShow { font:12px 'Segoe UI', system-ui, sans-serif; padding:6px 10px; background:#091522; "
       "color:#eaf5ff; border:1px solid #1c4766; border-radius:6px; cursor:pointer; }\n"
       ".panelHide:hover, .panelShow:hover { border-color:#4de1ff; }\n"
       # Light: the window's light colours over each page's own dark ones (same variable names).
       'html[data-theme="light"] { color-scheme:light; --bg:#f6f8fa; --panel:#ffffff; --line:#d5dee6; '
       "--text:#0f1b26; --muted:#5b6b78; --cyan:#0891b2; --amber:#b45309; }\n"
       'html[data-theme="light"] #map { background:#e9eef2; }\n'
       'html[data-theme="light"] aside { border-left-color:#d5dee6; }\n'
       'html[data-theme="light"] button, html[data-theme="light"] .panelHide { background:#eef3f7; color:#0f1b26; '
       "border-color:#c9d5df; }\n"
       'html[data-theme="light"] button.on { background:#dcebf3; color:#0b1620; }\n'
       'html[data-theme="light"] .leaflet-control-layers, html[data-theme="light"] .panelShow { background:#ffffff; '
       "color:#0f1b26; border-color:#d5dee6; }\n"
       'html[data-theme="light"] .row { border-bottom-color:#e5ebf0; }\n'
       'html[data-theme="light"] .row:hover { background:#eef6fa; }\n'
       'html[data-theme="light"] #find { background:#ffffff; border-color:#c9d5df; }\n'
       'html[data-theme="light"] #legendBar { border-color:#c9d5df; }\n'
       'html[data-theme="light"] .leaflet-tooltip.temp { text-shadow:0 0 3px #fff, 0 0 2px #fff; }\n'
       'html[data-theme="light"] .cap i { box-shadow:0 0 0 1px #0f1b26; }\n')

JS = """
// Light or dark, as in Jarvis's window (HEAD set it). ink(): a white mark would vanish on a light map.
function isLight() { return document.documentElement.dataset.theme === 'light'; }
function ink(c) { return isLight() && String(c).toLowerCase() === '#eaf5ff' ? '#0f1b26' : c; }
function addBaseLayers(map) {
  const osm = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  const esri = name => 'https://server.arcgisonline.com/ArcGIS/rest/services/' + name + '/MapServer/tile/{z}/{y}/{x}';
  const osmCredit = '&copy; OpenStreetMap contributors', esriCredit = 'Tiles &copy; Esri';
  const layers = {
    'Dark': L.tileLayer(osm, { attribution: osmCredit, maxZoom: 18, className: 'dark-tiles' }),
    'Dark (Esri)': L.tileLayer(esri('World_Street_Map'), { attribution: esriCredit, maxZoom: 18, className: 'dark-tiles' }),
    'Streets': L.tileLayer(osm, { attribution: osmCredit, maxZoom: 18 }),
    'Streets (Esri)': L.tileLayer(esri('World_Street_Map'), { attribution: esriCredit, maxZoom: 18 }),
    'Satellite': L.tileLayer(esri('World_Imagery'), { attribution: esriCredit, maxZoom: 18 }),
  };
  layers[isLight() ? 'Streets' : 'Dark'].addTo(map);
  for (const [name, spare] of [['Dark', 'Dark (Esri)'], ['Streets', 'Streets (Esri)']]) {
    let failed = 0;
    layers[name].on('tileerror', () => {          // OpenStreetMap didn't answer: Esri's map instead
      if (++failed === 4 && map.hasLayer(layers[name])) {
        map.removeLayer(layers[name]);
        layers[spare].addTo(map);
      }
    });
  }
  L.control.layers(layers, null, { position: 'topright' }).addTo(map);
  // Light/dark switched in Jarvis's window: this page follows, and so does the base map, unless you
  // picked another one here (satellite stays satellite).
  window.addEventListener('storage', e => {
    if (e.key !== 'jarvisTheme') return;
    const light = e.newValue === 'light';
    document.documentElement.dataset.theme = light ? 'light' : 'dark';
    const from = light ? ['Dark', 'Dark (Esri)'] : ['Streets', 'Streets (Esri)'];
    const to = light ? ['Streets', 'Streets (Esri)'] : ['Dark', 'Dark (Esri)'];
    from.forEach((name, i) => { if (map.hasLayer(layers[name])) { map.removeLayer(layers[name]); layers[to[i]].addTo(map); } });
  });
  return layers;
}
// The world ends at its edges: no endless scrolling sideways and no empty space above or below it.
// The farthest you can zoom out is the world filling the map, worked out again when the window changes
// size (or the side panel hides). Above 84 N and below 75 S there is only ice, so the map stops there.
const WORLD = L.latLngBounds([[-75, -180], [84, 180]]);
function fitWorld(map) {
  map.options.zoomSnap = 0.25;                     // a fraction of a zoom step, so the world fits closely
  map.options.maxBoundsViscosity = 1.0;            // a hard edge, not a rubber band
  map.options.worldCopyJump = false;
  map.setMaxBounds(WORLD);
  const fit = () => {
    map.setMinZoom(0);
    const z = map.getBoundsZoom(WORLD, true);      // the least zoom at which the world covers the view
    map.setMinZoom(z);
    if (map.getZoom() < z) map.setZoom(z, { animate: false });
    map.panInsideBounds(WORLD, { animate: false });
  };
  map.on('resize', fit);
  fit();
}
// The side panel can be hidden for a bigger map, and shown again (remembered for next time).
function panelToggle(map) {
  const main = document.querySelector('main'), aside = document.querySelector('main > aside');
  if (!main || !aside) return;
  const hide = document.createElement('button');
  hide.className = 'panelHide'; hide.type = 'button'; hide.textContent = 'Hide panel \u203a';
  hide.title = 'Hide this panel: a bigger map';
  aside.prepend(hide);
  const show = L.control({ position: 'topright' });
  show.onAdd = () => {
    const b = L.DomUtil.create('button', 'panelShow');
    b.type = 'button'; b.textContent = '\u2039 Panel'; b.title = 'Show the panel again';
    L.DomEvent.disableClickPropagation(b); b.addEventListener('click', () => set(false));
    return b;
  };
  function set(full) {
    main.classList.toggle('full', full);
    if (full) show.addTo(map); else show.remove();
    setTimeout(() => map.invalidateSize(), 60);
    try { localStorage.setItem('jarvisMapFull', full ? '1' : ''); } catch (e) {}
  }
  hide.addEventListener('click', () => set(true));
  let full = false;
  try { full = localStorage.getItem('jarvisMapFull') === '1'; } catch (e) {}
  if (full) set(true);
}
// Jarvis moves the map when asked ("show Sri Lanka and zoom in"): his window passes the
// move on. Only from the window's own address, and only numbers are used.
function followJarvis(map) {
  let mark = null;
  window.addEventListener('message', e => {
    if (e.origin !== window.location.origin || !e.data || typeof e.data !== 'object') return;
    const m = e.data;
    if (m.action === 'layer' && typeof m.layer === 'string' && typeof window.jarvisLayer === 'function') {
      window.jarvisLayer(m.layer);                 // the world weather map: "show me the wind"
    } else if (m.action === 'zoom_in') map.zoomIn(2);
    else if (m.action === 'zoom_out') map.zoomOut(2);
    else if (m.action === 'focus' && Number.isFinite(m.lat) && Number.isFinite(m.lon)) {
      map.flyTo([m.lat, m.lon], Number.isFinite(m.zoom) ? m.zoom : 7, { duration: 1.5 });
      if (mark) map.removeLayer(mark);
      mark = L.circleMarker([m.lat, m.lon], { radius: 9, color: '#ffb43b', weight: 3, fillOpacity: 0 }).addTo(map);
      if (typeof m.label === 'string') mark.bindTooltip(m.label.slice(0, 80), { permanent: true, direction: 'top' });
    }
  });
}
"""
