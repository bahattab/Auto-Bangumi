type Target = 'ar' | 'en';

const MAX_LENGTH = 2000;
const BATCH_SIZE = 50;
const RETRY_MS = 10 * 60 * 1000;

const ARABIC = /\p{Script=Arabic}/u;
const NON_LATIN = /(?!\p{Script=Latin})\p{L}/u;
const LETTER = /\p{L}/u;

/**
 * Whether external text should be translated for the current UI language.
 * `release`: torrent and file names, where Latin text is a name and tags.
 */
export function needsTranslation(
  text: string,
  target: Target,
  release = false
): boolean {
  if (text.length > MAX_LENGTH) return false;
  if (target === 'en') return NON_LATIN.test(text);
  if (ARABIC.test(text)) return false;
  return (release ? NON_LATIN : LETTER).test(text);
}

// key → translation; the original text marks a failure until RETRY_MS has passed
const cache = reactive(new Map<string, string>());
const pending = new Set<string>();
const queue = new Map<string, { text: string; target: Target }>();
let timer: ReturnType<typeof setTimeout> | undefined;

const keyOf = (text: string, target: Target) => `${target}\n${text}`;

async function send(target: Target, texts: string[]) {
  // Loaded on demand: both pull in the router, which most components do not need
  const [{ apiTranslate }, { useAuth }] = await Promise.all([
    import('@/api/translate'),
    import('@/hooks/useAuth'),
  ]);
  // The endpoint needs a session; a 401 here would log the user out
  if (!useAuth().isLoggedIn.value) {
    texts.forEach((text) => pending.delete(keyOf(text, target)));
    return;
  }
  let results: (string | null)[] = [];
  try {
    results = await apiTranslate.translate(texts, target);
  } catch {
    // Keep showing the original text
  }
  texts.forEach((text, i) => {
    const key = keyOf(text, target);
    pending.delete(key);
    cache.set(key, results[i] ?? text);
    if (results[i] == null) setTimeout(() => cache.delete(key), RETRY_MS);
  });
}

function flush() {
  timer = undefined;
  const items = [...queue.values()];
  queue.clear();
  for (const target of ['ar', 'en'] as const) {
    const texts = items.filter((i) => i.target === target).map((i) => i.text);
    for (let i = 0; i < texts.length; i += BATCH_SIZE)
      send(target, texts.slice(i, i + BATCH_SIZE));
  }
}

/**
 * Translate text that comes from outside (titles, feeds, errors, plugins) into
 * the UI language, for display only: never put the result into a form, a rule
 * or a request. `tr()` is reactive: it returns the original text at first and
 * the translation once it has arrived.
 */
export function useTranslator() {
  const { lang } = useMyI18n();

  function tr(text: string | null | undefined, release = false): string {
    if (!text) return '';
    const target = lang.value;
    if (target === 'zh-CN' || !needsTranslation(text, target, release))
      return text;
    const key = keyOf(text, target);
    const hit = cache.get(key);
    if (hit !== undefined) return hit;
    if (!pending.has(key)) {
      pending.add(key);
      queue.set(key, { text, target });
      timer ??= setTimeout(flush, 50);
    }
    return text;
  }

  /** Translate Markdown line by line, so headings, lists and code survive. */
  function trMarkdown(source: string): string {
    let fenced = false;
    return source
      .split('\n')
      .map((line) => {
        if (/^\s*(?:```|~~~)/.test(line)) fenced = !fenced;
        if (fenced) return line;
        const mark = /^\s*(?:(?:#+|[-*+>]|\d+\.)\s+)?/.exec(line)![0];
        return mark + tr(line.slice(mark.length));
      })
      .join('\n');
  }

  return { tr, trMarkdown };
}
