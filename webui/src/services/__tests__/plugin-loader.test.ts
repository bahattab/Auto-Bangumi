import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { PluginUiSlot } from '@autobangumi/plugin-ui';
import {
  loadPluginElement,
  moduleUrl,
  watchPluginErrors,
} from '../plugin-loader';

// happy-dom's default about:blank cannot be a URL base
beforeAll(() => {
  (window as any).happyDOM.setURL('http://ab.local/');
});

let counter = 0;

/** Each case uses its own plugin id so the module caches do not affect each other */
function makeSlot(): PluginUiSlot {
  counter += 1;
  return {
    plugin_id: `demo${counter}`,
    slot: 'bangumi.detail.tab',
    element: `ab-plugin-demo${counter}`,
    entry: 'web/index.js',
    title: { 'zh-CN': '演示' },
  };
}

function define(name: string) {
  customElements.define(name, class extends HTMLElement {});
}

describe('moduleUrl', () => {
  it('should point at the plugin web route with an absolute URL', () => {
    const url = moduleUrl({ plugin_id: 'my plugin', entry: 'web/index.js' });
    expect(url).toMatch(/^[a-z]+:/);
    expect(url).toContain('/api/v1/plugins/my%20plugin/web/index.js');
  });
});

describe('loadPluginElement', () => {
  it('should import a module once for repeated mounts', async () => {
    const slot = makeSlot();
    const importer = vi.fn(async () => define(slot.element));

    await loadPluginElement(slot, importer);
    await loadPluginElement(slot, importer);

    expect(importer).toHaveBeenCalledTimes(1);
    expect(importer).toHaveBeenCalledWith(moduleUrl(slot));
  });

  it('should reject when the module does not define the element', async () => {
    const slot = makeSlot();
    await expect(loadPluginElement(slot, async () => {})).rejects.toThrow(
      /not defined/
    );
  });

  it('should retry after a failed import', async () => {
    const slot = makeSlot();
    const importer = vi
      .fn()
      .mockRejectedValueOnce(new Error('404'))
      .mockImplementationOnce(async () => define(slot.element));

    await expect(loadPluginElement(slot, importer)).rejects.toThrow('404');
    await loadPluginElement(slot, importer);

    expect(importer).toHaveBeenCalledTimes(2);
  });
});

/** Make the define call's stack include the plugin script URL, simulating plugin module top-level code */
function defineFrom(pluginId: string, name: string, guarded = false) {
  const body = `
    if (!${guarded} || !customElements.get(name)) {
      customElements.define(name, class extends HTMLElement {});
    }
    //# sourceURL=http://ab.local/api/v1/plugins/${pluginId}/web/index.js`;
  // oxlint-disable-next-line no-new-func -- simulate a plugin script running in global scope
  new Function('name', body)(name);
}

describe('element ownership', () => {
  it('should reject an element that another plugin defined first', async () => {
    const slot = makeSlot();
    // Another plugin defined this plugin's declared element name first, so this plugin's own define is skipped by its guard
    const importer = async () => {
      defineFrom('squatter', slot.element);
      defineFrom(slot.plugin_id, slot.element, true);
    };

    await expect(loadPluginElement(slot, importer)).rejects.toThrow(
      /defined by plugin squatter/
    );
  });

  it('should accept an element that the plugin defined itself', async () => {
    const slot = makeSlot();
    await expect(
      loadPluginElement(slot, async () =>
        defineFrom(slot.plugin_id, slot.element)
      )
    ).resolves.toBeUndefined();
  });
});

describe('watchPluginErrors', () => {
  const stops: Array<() => void> = [];
  afterEach(() => stops.splice(0).forEach((stop) => stop()));

  function fire(filename: string) {
    window.dispatchEvent(
      new ErrorEvent('error', { filename, error: new Error('boom') })
    );
  }

  it('should report errors from that plugin script only', () => {
    const mine = vi.fn();
    const others = vi.fn();
    stops.push(watchPluginErrors('demo', mine), watchPluginErrors('x', others));

    fire('http://ab.local/api/v1/plugins/demo/web/index.js');

    expect(mine).toHaveBeenCalledTimes(1);
    expect(others).not.toHaveBeenCalled();
  });

  it('should ignore errors from host scripts', () => {
    const mine = vi.fn();
    stops.push(watchPluginErrors('demo', mine));

    fire('http://ab.local/assets/index-abc.js');

    expect(mine).not.toHaveBeenCalled();
  });

  it('should stop reporting after unsubscribing', () => {
    const mine = vi.fn();
    watchPluginErrors('demo', mine)();

    fire('http://ab.local/api/v1/plugins/demo/web/index.js');

    expect(mine).not.toHaveBeenCalled();
  });
});
