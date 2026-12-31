import en from '@/i18n/en.json';

/**
 * Map internal ids (extension points, permissions, renaming methods, ...) to i18n text: returns the translation
 * if `${group}.${id}` exists in en.json (. in the id becomes _ so it is not read as a key path),
 * and unlisted ids (e.g. custom ones from third-party plugins) unchanged.
 */
export function idLabel(
  t: (key: string) => string,
  group: string,
  id: string
): string {
  const key = `${group}.${id.replaceAll('.', '_')}`;
  return hasKey(key) ? t(key) : id;
}

/** Whether en.json has this message (tests keep the en and zh-CN key sets identical) */
export function hasKey(key: string): boolean {
  const found = key
    .split('.')
    .reduce<unknown>(
      (node, part) => (node as Record<string, unknown> | undefined)?.[part],
      en
    );
  // At build time the i18n plugin precompiles messages to ASTs (root node t is 0; in dev the key is not shortened and is type),
  // while in tests they are raw strings
  if (typeof found === 'string') return true;
  const node = found as { t?: unknown; type?: unknown } | undefined;
  return node?.t === 0 || node?.type === 0;
}
