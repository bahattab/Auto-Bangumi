/**
 * Tests for useMyI18n: a slow locale import must not override a later switch.
 */
import { ref } from 'vue';
import { flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

const gate = vi.hoisted(() => {
  let release!: () => void;
  const promise = new Promise<void>((r) => (release = r));
  return { promise, release };
});
// setup.ts stubs out createI18n; replace it with a minimal implementation that has a locale ref
vi.mock('vue-i18n', () => ({
  createI18n: () => ({
    global: { locale: ref('en'), setLocaleMessage: vi.fn(), t: vi.fn() },
  }),
}));
vi.mock('@/i18n/zh-CN.json', async () => {
  await gate.promise;
  return { default: {} };
});

describe('useMyI18n', () => {
  it('should keep the latest locale when an earlier import resolves late', async () => {
    const { useMyI18n } = await import('@/hooks/useMyI18n');
    const { lang, locale } = useMyI18n();
    lang.value = 'zh-CN';
    await flushPromises();
    lang.value = 'en';
    await flushPromises();
    expect(locale.value).toBe('en');

    gate.release();
    await new Promise((r) => setTimeout(r, 50));
    expect(locale.value).toBe('en');
  });
});

describe('Arabic messages', () => {
  it('should have the same keys and placeholders as English', async () => {
    const { default: en } = await import('@/i18n/en.json');
    const { default: ar } = await import('@/i18n/ar.json');
    // "key {a} {b}" for every message, whatever the order of the placeholders
    const shape = (node: object, prefix = ''): string[] =>
      Object.entries(node).flatMap(([key, value]) =>
        typeof value === 'string'
          ? [`${prefix}${key} ${value.match(/\{\w+\}|%s/g)?.sort() ?? ''}`]
          : shape(value, `${prefix}${key}.`)
      );
    expect(shape(ar)).toEqual(shape(en));
  });

  it('should switch the page to right-to-left', async () => {
    const { useMyI18n } = await import('@/hooks/useMyI18n');
    const { lang } = useMyI18n();
    lang.value = 'ar';
    await vi.waitFor(() => expect(document.documentElement.dir).toBe('rtl'));
    lang.value = 'en';
    await vi.waitFor(() => expect(document.documentElement.dir).toBe('ltr'));
  });
});
