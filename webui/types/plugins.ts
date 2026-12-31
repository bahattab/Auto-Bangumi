/** JSON Schema generated from a plugin config_model (only the subset needed to render forms) */
export interface JsonSchemaProperty {
  type?:
    | 'string'
    | 'integer'
    | 'number'
    | 'boolean'
    | 'array'
    | 'object'
    | 'null';
  title?: string;
  description?: string;
  default?: unknown;
  enum?: (string | number)[];
  format?: string;
  /** Secret field marked by ab_sdk.secret_field() */
  secret?: boolean;
  writeOnly?: boolean;
  items?: JsonSchemaProperty;
  /** Sub-fields of object types (e.g. array items) */
  properties?: Record<string, JsonSchemaProperty>;
  anyOf?: JsonSchemaProperty[];
  $ref?: string;
  minimum?: number;
  maximum?: number;
  /** Required sub-fields of object types (e.g. array items) */
  required?: string[];
}

export interface JsonSchema {
  title?: string;
  properties?: Record<string, JsonSchemaProperty>;
  required?: string[];
  $defs?: Record<string, JsonSchemaProperty>;
}

export type PluginState = 'active' | 'disabled' | 'error';

export interface PluginInfo {
  id: string;
  name: string;
  version: string;
  /** catalog: installed from the signed catalog; only these can be uninstalled in the UI */
  source: 'builtin' | 'catalog' | 'local' | 'pip';
  signed: boolean;
  state: PluginState;
  enabled: boolean;
  description: string;
  permissions: string[];
  error: string | null;
  config_schema: JsonSchema | null;
  options: Record<string, unknown>;
  /** Provider ids this plugin currently registers, grouped by extension point (non-empty only; empty when disabled) */
  providers: Partial<PluginProviders>;
}

export interface PluginsOverview {
  allow_unsigned: boolean;
  plugins: PluginInfo[];
}

/** Plugin in the signed catalog (GitHub release `plugins`), plus the locally installed version */
export interface CatalogEntry {
  id: string;
  name: string;
  version: string;
  kind: string;
  extension_points: string[];
  description: string;
  /** ab_sdk version range the plugin depends on */
  sdk: string;
  min_ab_version: string;
  authors: string[];
  permissions: string[];
  has_web: boolean;
  /** Source location: author repository and pinned commit */
  repo: string;
  commit: string;
  /** Plugin subdirectory in the repository, "." is the root */
  path: string;
  readme: string;
  installed_version: string | null;
  /** Catalog version is newer than installed (compared by the backend per PEP 440) */
  update_available: boolean;
}

/** Provider ids provided by the plugin, grouped by extension point */
export interface PluginProviders {
  downloader: string[];
  notifier: string[];
  search_site: string[];
  metadata_provider: string[];
  rename_strategy: string[];
}
