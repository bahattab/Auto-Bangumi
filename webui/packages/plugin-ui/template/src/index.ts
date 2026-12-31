import type { AbPluginElement } from '@autobangumi/plugin-ui';
import tokens from '@autobangumi/plugin-ui/tokens.css?inline';

// The element name must match element in the [[plugin.ui]] manifest section and
// start with ab-plugin-
const ELEMENT = 'ab-plugin-example';

class ExampleElement
  extends HTMLElement
  implements AbPluginElement<'settings.section'>
{
  // Set by the host before insertion into the document; declare emits no class
  // field, which would otherwise reset them to undefined on construction
  declare host: AbPluginElement['host'];
  declare context: AbPluginElement<'settings.section'>['context'];

  connectedCallback() {
    const root = this.shadowRoot ?? this.attachShadow({ mode: 'open' });
    root.innerHTML = `
      <style>
        ${tokens}
        button {
          padding: 6px 12px;
          border: none;
          border-radius: var(--ab-radius-sm);
          background: var(--ab-color-primary);
          color: #fff;
          font: inherit;
          cursor: pointer;
        }
      </style>
      <button type="button"></button>
    `;
    const button = root.querySelector('button')!;
    button.textContent = this.host.i18n.locale.startsWith('zh')
      ? '调用插件路由'
      : 'Call plugin route';
    button.addEventListener('click', async () => {
      try {
        // Relative path -> /api/v1/plugins/<plugin_id>/ping
        await this.host.api.get('ping');
        this.host.toast('OK');
      } catch (e) {
        this.host.toast(String(e), 'error');
      }
    });
  }
}

if (!customElements.get(ELEMENT))
  customElements.define(ELEMENT, ExampleElement);
