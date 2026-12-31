import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createAxiosMock } from '@/test/mocks/axios';
import { apiConfig } from '@/api/config';
import { useConfigStore } from '@/store/config';
import { type Config, initConfig } from '#/config';

vi.mock('@/utils/axios', () => ({ axios: createAxiosMock() }));

vi.mock('@/hooks/useApi', () => ({
  useApi: () => ({ execute: vi.fn() }),
}));

vi.mock('@/api/config', () => ({
  apiConfig: { getConfig: vi.fn(), updateConfig: vi.fn() },
}));

function clone(config: Config): Config {
  return JSON.parse(JSON.stringify(config));
}

describe('config store refreshGroup', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('replaces one group in both the draft and the snapshot, keeping other edits', async () => {
    const server = clone(initConfig);
    vi.mocked(apiConfig.getConfig).mockResolvedValue(clone(server));
    const store = useConfigStore();
    await store.getConfig();

    // The user changed another section (unsaved) while the plugin card saved the plugins section directly
    store.config.program.rss_time = 1234;
    server.plugins.enabled = { demo: true };
    vi.mocked(apiConfig.getConfig).mockResolvedValue(clone(server));
    await store.refreshGroup('plugins', ['enabled', 'options']);

    expect(store.config.plugins.enabled).toEqual({ demo: true });
    expect(store.config.program.rss_time).toBe(1234);
    // The plugins section no longer counts as unsaved; the program section is still dirty
    expect(store.dirtyGroups).toContain('program');
    expect(store.dirtyGroups).not.toContain('plugins');
  });

  it('should keep unsaved downloader and slot edits when only plugin fields are refreshed', async () => {
    const server = clone(initConfig);
    vi.mocked(apiConfig.getConfig).mockResolvedValue(clone(server));
    const store = useConfigStore();
    await store.getConfig();

    store.config.plugins.slots.downloader = 'nas';
    store.config.plugins.instances.push({
      ...store.config.plugins.instances[0],
      id: 'nas',
    });
    server.plugins.enabled = { demo: true };
    vi.mocked(apiConfig.getConfig).mockResolvedValue(clone(server));
    await store.refreshGroup('plugins', ['enabled', 'options']);

    expect(store.config.plugins.enabled).toEqual({ demo: true });
    expect(store.config.plugins.slots.downloader).toBe('nas');
    expect(store.config.plugins.instances.map((i) => i.id)).toEqual([
      'default',
      'nas',
    ]);
    // Instance and slots edits are still unsaved
    expect(store.dirtyGroups).toContain('plugins');
  });
});
