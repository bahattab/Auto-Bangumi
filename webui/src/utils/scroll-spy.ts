export interface SectionTop {
  id: string;
  /** Distance of the section's top edge from the scroll container's top edge (px) */
  top: number;
}

/** Tolerance for "scrolled to bottom" (px) */
const SCROLL_BOTTOM_EPSILON = 10;
/** A section whose top edge crosses this anchor line counts as current (px) */
export const SCROLL_ANCHOR_OFFSET = 80;

/**
 * Compute the highlighted section: at the bottom take the last one; else the last whose top crossed the anchor line,
 * else the first. Returns undefined for an empty list.
 */
export function pickActiveSection(
  tops: SectionTop[],
  atBottom: boolean
): string | undefined {
  if (tops.length === 0) return undefined;
  if (atBottom) return tops[tops.length - 1].id;
  let current = tops[0].id;
  for (const { id, top } of tops) {
    if (top <= SCROLL_ANCHOR_OFFSET) current = id;
  }
  return current;
}

/**
 * Whether the container is scrolled to the bottom. Content shorter than a screen, with no scrolling, does not count,
 * otherwise the last section would stay highlighted.
 */
export function isAtBottom({
  scrollTop,
  scrollHeight,
  clientHeight,
}: Pick<HTMLElement, 'scrollTop' | 'scrollHeight' | 'clientHeight'>): boolean {
  return (
    scrollHeight - clientHeight > SCROLL_BOTTOM_EPSILON &&
    scrollHeight - scrollTop - clientHeight <= SCROLL_BOTTOM_EPSILON
  );
}
