import type { Config } from '#/config';

/** Compare the config section by section; return names of sections with unsaved changes (in Config key order) */
export function dirtyConfigGroups(
  saved: Config,
  current: Config
): Array<keyof Config> {
  const keys = Object.keys(saved) as Array<keyof Config>;
  return keys.filter(
    (key) => JSON.stringify(saved[key]) !== JSON.stringify(current[key])
  );
}
