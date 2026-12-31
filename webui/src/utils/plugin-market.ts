import type { CatalogEntry } from '#/plugins';

/** Plugin market categories: extension points grouped into a few user-understandable ones */
export type MarketCategory =
  | 'source'
  | 'notify'
  | 'organize'
  | 'interface'
  | 'other';
export type MarketState = 'installed' | 'update' | 'available';

export const MARKET_CATEGORIES: MarketCategory[] = [
  'source',
  'notify',
  'organize',
  'interface',
  'other',
];
export const MARKET_STATES: MarketState[] = [
  'installed',
  'update',
  'available',
];

// Extension point id (ab_sdk.points) → category; unlisted extension points go to other
const POINT_CATEGORY: Record<string, MarketCategory> = {
  search_site: 'source',
  metadata_provider: 'source',
  'http.request': 'source',
  notifier: 'notify',
  message_template: 'notify',
  rename_strategy: 'organize',
  media_files: 'organize',
  conflict_policy: 'organize',
  api_router: 'interface',
  mcp_tool: 'interface',
  mcp_resource: 'interface',
};

/** A plugin's categories; a plugin with several extension points may belong to several */
export function categoriesOf(entry: CatalogEntry): MarketCategory[] {
  const found = new Set(
    entry.extension_points.map((p) => POINT_CATEGORY[p] ?? 'other')
  );
  if (entry.has_web) found.add('interface');
  if (!found.size) found.add('other');
  return MARKET_CATEGORIES.filter((c) => found.has(c));
}

export function entryState(entry: CatalogEntry): MarketState {
  if (!entry.installed_version) return 'available';
  // The local version is newer than the catalog (catalog rolled back): offer no update, to avoid "updating" to an older one
  return entry.installed_version !== entry.version && entry.update_available
    ? 'update'
    : 'installed';
}

export interface MarketFilter {
  query: string;
  category: MarketCategory | 'all';
  state: MarketState | 'all';
}

function matchesQuery(entry: CatalogEntry, query: string) {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [entry.name, entry.id, entry.description, ...entry.authors].some(
    (text) => text.toLowerCase().includes(q)
  );
}

/** Plugin count per category (and "all") after search and status filters; each plugin counts once in "all" */
export function categoryCounts(
  entries: CatalogEntry[],
  filter: Omit<MarketFilter, 'category'>
): Record<MarketCategory | 'all', number> {
  const counts = {
    all: 0,
    source: 0,
    notify: 0,
    organize: 0,
    interface: 0,
    other: 0,
  };
  for (const entry of filterEntries(entries, { ...filter, category: 'all' })) {
    counts.all += 1;
    for (const c of categoriesOf(entry)) counts[c] += 1;
  }
  return counts;
}

export function filterEntries(
  entries: CatalogEntry[],
  { query, category, state }: MarketFilter
): CatalogEntry[] {
  return entries.filter(
    (entry) =>
      (category === 'all' || categoriesOf(entry).includes(category)) &&
      (state === 'all' || entryState(entry) === state) &&
      matchesQuery(entry, query)
  );
}

/** Difference in declared permissions before and after an update */
export function permissionDiff(before: string[], after: string[]) {
  return {
    kept: after.filter((p) => before.includes(p)),
    added: after.filter((p) => !before.includes(p)),
    removed: before.filter((p) => !after.includes(p)),
  };
}

/** Location of the plugin source on GitHub: repository, pinned commit and subdirectory */
export function sourceUrl(entry: CatalogEntry): string {
  const path = entry.path && entry.path !== '.' ? `/${entry.path}` : '';
  return `https://github.com/${entry.repo}/tree/${entry.commit}${path}`;
}

// The last successfully fetched catalog: still browsable when unreachable (install needs network and is disabled then)
const CACHE_KEY = 'plugin_market_catalog';

export interface CachedCatalog {
  entries: CatalogEntry[];
  fetchedAt: number;
}

export function readCachedCatalog(): CachedCatalog | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    return raw ? (JSON.parse(raw) as CachedCatalog) : null;
  } catch {
    return null;
  }
}

export function writeCachedCatalog(cache: CachedCatalog) {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(cache));
  } catch {
    // Private mode or storage full: only the offline cache is lost
  }
}
