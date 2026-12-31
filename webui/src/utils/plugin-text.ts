import { hasKey } from './id-label';
import type { SchemaField } from './plugin-schema';
import type { PluginInfo } from '#/plugins';

type Translate = (key: string) => string;
type Plugin = Pick<PluginInfo, 'id' | 'source'>;

/**
 * Names, descriptions and config field text of built-in plugins: the manifest and config_model have one language, so the
 * frontend provides a translation for each under `builtin_plugins.<id>`. Plugins not listed (third-party) show
 * the backend's text as is.
 */
function root(plugin: Plugin): string | null {
  // Looking up by id would let a third-party plugin with the same id borrow a built-in plugin's text
  return plugin.source === 'builtin'
    ? `builtin_plugins.${plugin.id.replaceAll('-', '_')}`
    : null;
}

function pick(t: Translate, key: string | null, fallback: string): string {
  return key !== null && hasKey(key) ? t(key) : fallback;
}

export function pluginName(
  t: Translate,
  plugin: Plugin & { name: string }
): string {
  const base = root(plugin);
  return pick(t, base && `${base}.name`, plugin.name);
}

export function pluginDescription(
  t: Translate,
  plugin: Plugin & { description: string }
): string {
  const base = root(plugin);
  return pick(t, base && `${base}.description`, plugin.description);
}

/** Field text: `fields.<key>.title / description`; sub-fields of object arrays nest under the parent field */
export function localizeFields(
  t: Translate,
  plugin: Plugin,
  fields: SchemaField[]
): SchemaField[] {
  const base = root(plugin);
  return base ? localizeUnder(t, `${base}.fields`, fields) : fields;
}

function localizeUnder(
  t: Translate,
  parent: string,
  fields: SchemaField[]
): SchemaField[] {
  return fields.map((field) => {
    const base = `${parent}.${field.key}`;
    return {
      ...field,
      label: pick(t, `${base}.title`, field.label),
      description: pick(t, `${base}.description`, field.description),
      itemFields: localizeUnder(t, base, field.itemFields),
    };
  });
}

/** Text for backend blocked reason codes (e.g. not_enabled); other errors are shown as is */
export function pluginReason(t: Translate, error: string): string {
  return pick(t, `config.plugins_set.reason.${error}`, error);
}
