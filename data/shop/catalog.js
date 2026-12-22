/* The demo shop's catalog as it was when these requests were written. The website's own has grown since. */
import { defineCatalog } from '../../../malleabo/packages/core/dist/index.js';

const METRICS = ['revenue', 'orders', 'visits', 'refunds', 'aov', 'conversion'];
const R = [7, 30, 90], DAILY = ['revenue', 'orders', 'visits', 'refunds'];
const ranking = by => ({ name: 'Top products', about: 'Best sellers: products ranked by money or by units sold', sizes: ['m', 'l'], props: { [by]: ['revenue', 'units'], limit: { min: 3, max: 8 } }, defaults: { [by]: 'revenue', limit: 5 } });
const shared = {
  Kpi: { name: 'Key number', about: 'One big number against the previous period: money coming in, how many orders, visitors, returns, average basket, or the share of visitors who buy', sizes: ['s', 'm'], props: { metric: METRICS, days: R }, defaults: { metric: 'revenue', days: 30 } },
  TrendChart: { name: 'Daily chart', about: 'A chart per day of money coming in, orders, visitors or returns', sizes: ['m', 'l'], props: { metric: DAILY, days: R, style: ['line', 'bar'] }, defaults: { metric: 'revenue', days: 30, style: 'line' } },
  OrdersTable: { name: 'Orders list', about: 'The list of single orders with customer and total: all, still to be sent out, sent, or refunded', sizes: ['m', 'l'], props: { status: ['all', 'unfulfilled', 'fulfilled', 'refunded'], limit: { min: 3, max: 12 } }, defaults: { status: 'all', limit: 5 } },
};
const catalogs = {
  1: defineCatalog({ version: 1, widgets: { ...shared, TopProducts: ranking('by'), LowStock: { name: 'Low stock', about: 'Products that are running out and need reordering', sizes: ['m', 'l'], props: { threshold: { min: 1, max: 70 } }, defaults: { threshold: 12 } } } }),
  2: defineCatalog({ version: 2, widgets: { ...shared, ProductRanking: ranking('rankBy') }, migrations: [{ to: 2, renameWidget: { TopProducts: 'ProductRanking' }, renameProp: { TopProducts: { by: 'rankBy' } } }] }),
};
export const catalog = catalogs[1];
