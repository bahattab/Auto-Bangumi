import { flushPromises } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.unmock('@/hooks/useTranslator');
const translate = vi.hoisted(() => vi.fn());
const state = vi.hoisted(() => ({
  lang: { value: 'ar' },
  isLoggedIn: { value: true },
}));
vi.mock('@/api/translate', () => ({ apiTranslate: { translate } }));
vi.mock('@/hooks/useMyI18n', () => ({ useMyI18n: () => state }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => state }));

const { needsTranslation, useTranslator } =
  await import('@/hooks/useTranslator');

async function settle() {
  await vi.dynamicImportSettled();
  vi.advanceTimersByTime(60);
  await vi.dynamicImportSettled();
  await flushPromises();
}

beforeEach(() => {
  vi.useFakeTimers();
  translate.mockReset();
  state.lang.value = 'ar';
  state.isLoggedIn.value = true;
});

describe('needsTranslation', () => {
  it.each([
    ['葬送のフリーレン', 'en', false, true],
    ['Frieren', 'en', false, false],
    ['Pokémon 2', 'en', false, false],
    ['Frieren', 'ar', false, true],
    ['فريرن على Netflix', 'ar', false, false],
    ['2024 - 07', 'ar', false, false],
    ['[Group] Frieren - 07 [1080p]', 'ar', true, false],
    ['[字幕组] 葬送的芙莉莲 - 07', 'ar', true, true],
    ['長'.repeat(2001), 'ar', false, false],
  ] as const)('%s → %s (release %s): %s', (text, target, release, expected) => {
    expect(needsTranslation(text, target, release)).toBe(expected);
  });
});

describe('useTranslator', () => {
  it('should show the original, batch the requests and then the translation', async () => {
    translate.mockResolvedValue(['واحد', 'اثنان']);
    const { tr } = useTranslator();
    expect([tr('one'), tr('two'), tr('one')]).toEqual(['one', 'two', 'one']);
    await settle();
    expect(translate).toHaveBeenCalledExactlyOnceWith(['one', 'two'], 'ar');
    expect([tr('one'), tr('two')]).toEqual(['واحد', 'اثنان']);
  });

  it('should keep the original after a failure and retry later', async () => {
    translate.mockRejectedValueOnce(new Error('offline'));
    const { tr } = useTranslator();
    tr('three');
    await settle();
    expect(tr('three')).toBe('three');
    await settle();
    expect(translate).toHaveBeenCalledTimes(1);

    translate.mockResolvedValue(['ثلاثة']);
    vi.advanceTimersByTime(10 * 60 * 1000);
    tr('three');
    await settle();
    expect(tr('three')).toBe('ثلاثة');
  });

  it.each([
    ['the Chinese interface', () => (state.lang.value = 'zh-CN')],
    ['a logged-out user', () => (state.isLoggedIn.value = false)],
  ])('should send nothing for %s', async (_, arrange) => {
    arrange();
    expect(useTranslator().tr('four')).toBe('four');
    await settle();
    expect(translate).not.toHaveBeenCalled();
  });

  it('should keep Markdown marks and code blocks', async () => {
    translate.mockImplementation(async (texts: string[]) =>
      texts.map((t) => `<${t}>`)
    );
    const source = '## Fixed\n- a bug\n```\nrun me\n```';
    const { trMarkdown } = useTranslator();
    trMarkdown(source);
    await settle();
    expect(trMarkdown(source)).toBe('## <Fixed>\n- <a bug>\n```\nrun me\n```');
  });
});
