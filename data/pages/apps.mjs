/* Apps with pages, for pages.mjs. `node data/pages/apps.mjs dev` prints what the people writing requests may know. */
import { defineCatalog, openPage, resolve } from '../../../malleabo/packages/core/dist/index.js';
import { catalogs } from '../../../website/public/shop.js';
import { app } from '../../tests.js';

const SIDEBAR = { name: 'Sidebar', about: "The menu with the app's pages", sizes: ['s'], sides: ['left', 'right'], props: {}, defaults: {} };
/** Gives one of the older test apps some pages. A page: [id, about, its widgets, options]. */
function paged(file, pages) {
  const { about, catalog, tree } = app(`data/heldout/${file}.txt`), node = type => tree.nodes.find(n => n.type === type) ?? (() => { throw Error(type); })();
  return { about, catalog: defineCatalog({ version: 1, widgets: { ...catalog.widgets, Sidebar: SIDEBAR }, frame: [{ id: 'sidebar', type: 'Sidebar', size: 's', side: 'left', props: {} }],
    pages: Object.fromEntries(pages.map(([id, what, types, more]) => [id, { about: what, pill: true, ...more, base: { density: 'comfortable', nodes: types.map(node) } }])) }) };
}
export const PARTS = { seen: ['shop'], dev: ['shop', 'bakery', 'campground'], test: ['shop', 'newsroom', 'marina'] };
export const apps = {
  shop: () => ({ about: 'Dashboard of an online shop', catalog: catalogs.before }),
  bakery: () => paged('dev_bakery', [
    ['today', 'What needs baking and delivering today', ['BakeList', 'VanMap', 'FlourGauge']],
    ['wholesale', 'Orders from cafes and hotels, and who still has to pay', ['OrderTable', 'StandingOrders']],
    ['figures', 'What sells and what gets thrown away', ['ProductChart', 'WasteNumber'], { pill: 'optional' }],
    ['inspection', 'The hygiene records for the food inspector', ['WasteNumber', 'FlourGauge'], { malleable: false }]]),
  campground: () => paged('dev_campground', [
    ['front-desk', 'Who arrives and leaves today, and which pitches are free', ['SiteMap', 'ArrivalsList', 'DeparturesList']],
    ['bookings', 'Reservations for the coming months, and how full it gets', ['BookingCalendar', 'OccupancyChart']],
    ['upkeep', 'Repairs around the site, and the weather to plan them by', ['RepairList', 'ForecastCard'], { pill: 'optional' }],
    ['owners', 'The summary for the owners', ['ShopNumber', 'OccupancyChart', 'ReviewFeed'], { malleable: false }]]),
  newsroom: () => paged('test_newsroom', [
    ['desk', 'Stories being written, and headlines coming in', ['StoryBoard', 'WireFeed']],
    ['planning', 'Upcoming events, and who covers them', ['EventDiary', 'ReporterMap']],
    ['audience', 'Who reads us: traffic, popular articles and subscribers', ['ReaderChart', 'TopStories', 'SubscriberCount'], { pill: 'optional' }],
    ['legal', 'Corrections and complaints, for the lawyers', ['CorrectionsLog'], { malleable: false }]]),
  marina: () => paged('test_marina', [
    ['harbour', 'The pontoons and today\'s boats', ['BerthMap', 'ArrivalsBoard', 'TideCard']],
    ['accounts', 'Mooring fees and fuel takings', ['BerthFees', 'FuelSales']],
    ['boatyard', 'The hoist, and the wind for lifting', ['LiftCalendar', 'WindGauge'], { pill: 'optional' }],
    ['security', 'The gate and the alarms, run by the guard company', ['SecurityFeed'], { malleable: false }]]),
};
/** An app with one of its pages open. */
export function open(name, page) { const { about, catalog: all } = apps[name](), catalog = openPage(all, page); return { about, catalog, tree: resolve(catalog, []).tree }; }

if (process.argv[1]?.endsWith('apps.mjs')) for (const name of PARTS[process.argv[2]]) {
  const { about, catalog } = apps[name]();
  console.log(`\n## ${name}: ${about}\nPages (id, title, what it is for, whether it is in the sidebar now, widgets on it):`);
  for (const [id, p] of Object.entries(catalog.pages)) console.log(`- ${id} | ${p.name ?? id[0].toUpperCase() + id.slice(1).replace('-', ' ')} | ${p.about} | ${p.malleable === false ? 'in the sidebar, LOCKED: its widgets can\'t be changed' : p.pill === 'optional' ? 'not in the sidebar, can be added' : 'in the sidebar'} | ${p.base.nodes.map(n => n.type).join(', ')}`);
  console.log('Widgets:'); for (const [t, d] of Object.entries(catalog.widgets)) if (t !== 'Sidebar') console.log(`- ${t}: ${d.about}`);
}
