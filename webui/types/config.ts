import type { TupleToUnion } from './utils';

/** Download method */
export type DownloaderType = ['qbittorrent', 'aria2'];
/** rss parser language */
export type RssParserLang = ['zh', 'en', 'jp'];
/** RSS title parsing engine (tokenizer is still in Preview) */
export type RssParserEngine = ['classic', 'tokenizer'];
/** Renaming method */
export type RenameMethod = ['pn', 'advance', 'none'];
/** Conflict handling policy for revised-version file names */
export type RevisionConflictPolicy = ['hold', 'replace'];
/** Proxy type */
export type ProxyType = ['http', 'https', 'socks5'];
/** Notification type */
export type NotificationType = [
  'telegram',
  'discord',
  'bark',
  'server-chan',
  'wecom',
  'gotify',
  'pushover',
  'webhook',
];
/** LLM provider id (three built in + presets/plugins, open set) */
export type LLMProviderId = string;
/** Credential/model/endpoint overrides for a single provider */
export interface LLMProviderOverride {
  api_key: string;
  model: string;
  base_url: string;
}
/** LLM parsing mode (fallback: regex first; primary: LLM first) */
export type LLMParseMode = ['fallback', 'primary'];

export interface Program {
  rss_time: number;
  rename_time: number;
  webui_port: number;
}

/** Connection parameters of a downloader instance (plugins.instances[].options) */
export interface DownloaderOptions {
  host: string;
  username: string;
  password: string;
  path: string;
  ssl: boolean;
}
export interface RssParser {
  enable: boolean;
  engine: TupleToUnion<RssParserEngine>;
  filter: Array<string>;
  language: TupleToUnion<RssParserLang>;
}
export interface BangumiManage {
  enable: boolean;
  eps_complete: boolean;
  group_tag: boolean;
  remove_bad_torrent: boolean;
  track_orphans: boolean;
}
export interface Log {
  debug_enable: boolean;
}
export interface Proxy {
  enable: boolean;
  type: TupleToUnion<ProxyType>;
  host: string;
  port: number;
  username: string;
  password: string;
}
/** External data source addresses and credentials (TMDB / bgm.tv): mirrors and self-supplied key */
export interface Network {
  tmdb_base_url: string;
  /** Empty falls back to the built-in shared key */
  tmdb_api_key: string;
  bgm_base_url: string;
}
/** Notification provider configuration */
export interface NotificationProviderConfig {
  /** Built-in channel, or a plugin channel id */
  type: TupleToUnion<NotificationType> | (string & {});
  enabled: boolean;
  // Common fields
  token?: string;
  chat_id?: string;
  // Provider-specific fields
  webhook_url?: string;
  server_url?: string;
  device_key?: string;
  user_key?: string;
  api_token?: string;
  template?: string;
  url?: string;
  // Optional Bark push parameters
  sound?: string;
  group?: string;
  level?: string;
  icon?: string;
}

export interface Notification {
  enable: boolean;
  providers: NotificationProviderConfig[];
}
export interface LLM {
  enable: boolean;
  provider: LLMProviderId;
  api_key: string;
  model: string;
  /** Custom endpoint, used only by the openai provider; empty string means the official API */
  base_url: string;
  mode: TupleToUnion<LLMParseMode>;
  /** Per-request timeout (seconds) */
  timeout: number;
  /** Parse result cache lifetime (seconds), 0 = off */
  cache_ttl: number;
  /** Maximum concurrent requests */
  max_concurrency: number;
  /** Consecutive failures before the circuit breaker trips */
  failure_threshold: number;
  /** How long calls pause after tripping (seconds) */
  failure_backoff: number;
  /** Credential/model/endpoint overrides keyed by provider id */
  providers: Record<string, LLMProviderOverride>;
}

/**
 * Access control for the login endpoint and MCP server.
 *  Whitelist entries are IPv4/IPv6 CIDR strings (e.g. "192.168.0.0/16").
 *  An empty login_whitelist allows all IPs; an empty mcp_whitelist denies all IP-based MCP access.
 */
export interface Security {
  login_whitelist: string[];
  login_tokens: string[];
  mcp_whitelist: string[];
  mcp_tokens: string[];
}

/** Online auto-update config */
export interface Update {
  /** Update channel: stable = releases only; beta includes pre-releases */
  channel: 'stable' | 'beta';
  /** Whether to check for updates once on entering settings */
  auto_check: boolean;
}

/** One instance of a multi-instance extension point (currently only downloader) */
export interface PluginInstance {
  id: string;
  point: string;
  /** Built-in type, or a plugin Provider id */
  provider: TupleToUnion<DownloaderType> | (string & {});
  options: Record<string, unknown>;
}

/** Provider selection: extension point → Provider id; for downloader it is an instance id */
export interface PluginSlots {
  downloader: string;
  /** Built-in method, or a plugin renaming method id (e.g. template) */
  rename_strategy: TupleToUnion<RenameMethod> | (string & {});
  conflict_policy: TupleToUnion<RevisionConflictPolicy> | (string & {});
  media_files: string;
}

/** Plugin system config; unset enable state means built-ins enabled, other sources disabled */
export interface Plugins {
  /** Allow loading unsigned (local directory / pip) plugins */
  allow_unsigned: boolean;
  enabled: Record<string, boolean>;
  options: Record<string, Record<string, unknown>>;
  /** Explicit hook order per extension point (list of plugin ids) */
  hook_order: Record<string, string[]>;
  slots: PluginSlots;
  instances: PluginInstance[];
}

/** Display-only translation of external text */
export interface Translator {
  enable: boolean;
  /** LibreTranslate-compatible server; empty = public services */
  base_url: string;
  api_key: string;
}

export interface Config {
  program: Program;
  rss_parser: RssParser;
  bangumi_manage: BangumiManage;
  log: Log;
  proxy: Proxy;
  network: Network;
  translator: Translator;
  notification: Notification;
  llm: LLM;
  security: Security;
  update: Update;
  plugins: Plugins;
}

export const initConfig: Config = {
  program: {
    rss_time: 0,
    rename_time: 0,
    webui_port: 0,
  },
  rss_parser: {
    enable: true,
    engine: 'classic',
    filter: [],
    language: 'zh',
  },
  bangumi_manage: {
    enable: true,
    eps_complete: true,
    group_tag: true,
    remove_bad_torrent: true,
    track_orphans: true,
  },
  log: {
    debug_enable: false,
  },
  proxy: {
    enable: false,
    type: 'http',
    host: '',
    port: 0,
    username: '',
    password: '',
  },
  network: {
    // Keep in sync with the Network defaults in backend/src/module/models/config.py
    tmdb_base_url: 'https://api.themoviedb.org',
    tmdb_api_key: '',
    bgm_base_url: 'https://api.bgm.tv',
  },
  translator: {
    enable: true,
    base_url: '',
    api_key: '',
  },
  notification: {
    enable: false,
    providers: [],
  },
  llm: {
    enable: false,
    provider: 'openai',
    api_key: '',
    model: 'gpt-6.1-terra',
    base_url: '',
    mode: 'fallback',
    // Keep in sync with the LLM defaults in backend/src/module/models/config.py
    timeout: 20,
    cache_ttl: 900,
    max_concurrency: 2,
    failure_threshold: 3,
    failure_backoff: 300,
    providers: {},
  },
  security: {
    login_whitelist: [],
    login_tokens: [],
    mcp_whitelist: [],
    mcp_tokens: [],
  },
  update: {
    channel: 'stable',
    auto_check: true,
  },
  plugins: {
    allow_unsigned: false,
    enabled: {},
    options: {},
    hook_order: {},
    slots: {
      downloader: 'default',
      rename_strategy: 'pn',
      conflict_policy: 'hold',
      media_files: 'default',
    },
    instances: [
      {
        id: 'default',
        point: 'downloader',
        provider: 'qbittorrent',
        options: { host: '', username: '', password: '', path: '', ssl: false },
      },
    ],
  },
};
