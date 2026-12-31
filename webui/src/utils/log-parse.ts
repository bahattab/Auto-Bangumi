export type LogLevel = 'INFO' | 'WARNING' | 'ERROR' | 'DEBUG';

export interface LogEntry {
  index: number;
  date: string;
  type: string;
  /** Source module (e.g. module.core.context); empty string if it cannot be parsed */
  module: string;
  content: string;
}

// Two module prefix formats, split into the module field:
// old log files: "LEVEL::module.path:message" (leftover lines from QueueHandler's default formatting)
// new format: "module.path: message" (requires a dot, so "Error:" and the like are not taken for a module)
const LEGACY_MODULE_PREFIX = /^(?:INFO|WARNING|ERROR|DEBUG)::([\w.]+):/;
const MODULE_PREFIX = /^([A-Z_]\w*(?:\.\w+)+): /i;

export type LogLevelCounts = Record<LogLevel, number>;

/** Parse raw log text: start from the latest Version line and keep only the newest maxLines lines */
export function parseLogLines(raw: string, maxLines = 1000): LogEntry[] {
  const list = raw
    .trim()
    .split('\n')
    .filter((i) => i !== '');
  const startIndex = list.findIndex((i) => /Version/.test(i));

  return list
    .slice(startIndex === -1 ? 0 : startIndex)
    .slice(-maxLines)
    .map((i, index) => {
      const date = i.match(/\[\d+-\d+-\d+ \d+:\d+:\d+\]/)?.[0] || '';
      const type = i.match(/(INFO)|(WARNING)|(ERROR)|(DEBUG)/)?.[0] || '';
      let content = i.replace(date, '').replace(`${type}:`, '').trim();

      const moduleMatch =
        content.match(LEGACY_MODULE_PREFIX) ?? content.match(MODULE_PREFIX);
      const module = moduleMatch?.[1] ?? '';
      if (moduleMatch) {
        content = content.slice(moduleMatch[0].length).trim();
      }

      return { index, date, type, module, content };
    })
    .filter((entry) => entry.content !== '');
}

export function countLogLevels(entries: LogEntry[]): LogLevelCounts {
  const counts: LogLevelCounts = { INFO: 0, WARNING: 0, ERROR: 0, DEBUG: 0 };
  for (const entry of entries) {
    if (entry.type in counts) counts[entry.type as LogLevel] += 1;
  }
  return counts;
}
