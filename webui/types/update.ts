/** Update channel: stable = releases only; beta includes pre-releases */
export type UpdateChannel = 'stable' | 'beta';

/** `GET /api/v1/update/check` response body */
export interface UpdateInfo {
  current: string;
  latest: string | null;
  has_update: boolean;
  channel: UpdateChannel;
  notes: string;
  published_at: string | null;
  is_prerelease: boolean;
  bundle_url: string | null;
  sha256_url: string | null;
  /** Currently applied overlay version (null if none) */
  applied_version: string | null;
  /** Whether there is a backup to roll back to */
  can_rollback: boolean;
  error: string | null;
}

/** `POST /api/v1/update/apply` and `/rollback` response body */
export interface UpdateApplyResult {
  success: boolean;
  message: string;
  version: string | null;
  restart_required: boolean;
}

/** Progress payload pushed by the SSE `update` event */
export interface UpdateProgress {
  phase:
    | 'idle'
    | 'checking'
    | 'downloading'
    | 'verifying'
    | 'unpacking'
    | 'promoting'
    | 'restarting'
    | 'error'
    | 'done';
  percent: number;
  message: string;
  version: string | null;
  restart_required: boolean;
  error: string | null;
}
