/**
 * Building search source URL templates for NexusPHP PT sites (e.g. Audiences.me).
 *
 * NexusPHP's torrentrss.php authenticates with a passkey in the URL; linktype=dl makes
 * item links point to the .torrent download URL, which qBittorrent can fetch directly.
 *
 * Note: stock (newer) NexusPHP has disabled the search parameter of torrentrss.php
 * (`$searchstr = null` is hardcoded), so this template returns the latest torrents for any
 * search term; only sites/forks that kept search support really filter by term. The UI
 * hint asks users to verify this on the site themselves.
 *
 * Category params must use the per-category switch form cat<ID>=1 (torrentrss.php only recognizes
 * params of the form /^(cat|sou|med|...)\d+$/); a bare cat=<ID> is silently ignored.
 *
 * Returns the URL template for the backend search_provider: the backend replaces the literal "%s"
 * with the search term, so it must stay unencoded.
 */

export interface NexusPhpProviderOptions {
  baseUrl: string;
  passkey: string;
  /**
   * NexusPHP category IDs (e.g. 402 for series/anime on Audiences.me), several may be
   *  comma-separated; empty means no filtering
   */
  categoryId?: string;
}

function parseCategoryIds(input: string | undefined): string[] {
  return (input ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Category ID input validation: empty = no filter; otherwise each comma-separated part must be all digits */
export function isValidNexusPhpCategoryIds(input: string): boolean {
  return parseCategoryIds(input).every((id) => /^\d+$/.test(id));
}

export function buildNexusPhpSearchUrl(
  options: NexusPhpProviderOptions
): string {
  let base = options.baseUrl.trim().replace(/\/+$/, '');
  if (!/^https?:\/\//i.test(base)) {
    base = `https://${base}`;
  }
  const passkey = encodeURIComponent(options.passkey.trim());
  const catParams = parseCategoryIds(options.categoryId)
    .map((id) => `&cat${encodeURIComponent(id)}=1`)
    .join('');
  return `${base}/torrentrss.php?rows=50&linktype=dl&passkey=${passkey}${catParams}&search=%s`;
}
