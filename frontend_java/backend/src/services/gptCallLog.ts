import fs from 'fs';
import path from 'path';
import { clipDeepForLog } from './openai';

/** What kind of timed step this log row represents. */
export type GptCallLogKind =
  | 'gpt'
  | 'conversation'
  | 'blob'
  | 'endpoint'
  | 'tool'
  | 'setup'
  | 'timing';

export type GptCallLogEntry = {
  step: number;
  kind: GptCallLogKind;
  label: string;
  /** ISO timestamp when the step finished (or was recorded). */
  at: string;
  /** ISO timestamp when the step started. */
  startedAt?: string;
  /** Wall time for this step in milliseconds. */
  durationMs?: number;
  /** Stream only: ms from request start to first visible model token. */
  firstTokenMs?: number;
  ok?: boolean;
  error?: string;
  /** Compact structured detail (endpoint URLs, ids, counts, …). */
  detail?: unknown;
  /** Request body sent to Azure (tools may be abbreviated; long strings truncated). */
  request?: unknown;
  /** Raw Responses API body (stream: response.completed.response). Long strings truncated. */
  response?: unknown;
};

export type GptCallLogDocument = {
  version: 2;
  query: string;
  mode: string;
  chatSessionId?: string;
  conversationId?: string;
  startedAt: string;
  finishedAt?: string;
  /** Wall time for the whole agent turn. */
  totalDurationMs?: number;
  filePath?: string;
  calls: GptCallLogEntry[];
};

export type GptCallPhaseInput = {
  kind?: GptCallLogKind;
  label: string;
  durationMs?: number;
  startedAtMs?: number;
  endedAtMs?: number;
  ok?: boolean;
  error?: string;
  detail?: unknown;
};

function slugifyQuery(query: string): string {
  const s = String(query || '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 48)
    .replace(/[^\w\u3040-\u30ff\u3400-\u9fff\- ]+/g, '')
    .replace(/\s+/g, '-');
  return s || 'query';
}

function resolveLogDir(): string {
  const cwd = process.cwd();
  const base = path.basename(cwd).toLowerCase() === 'backend' ? path.resolve(cwd, '..') : cwd;
  return path.join(base, 'logs', 'gpt-calls');
}

/** Abbreviate tools array: step1 keeps short desc; step≥2 keeps names only. */
function compactRequestTools(request: unknown, step: number): unknown {
  if (!request || typeof request !== 'object' || Array.isArray(request)) return request;
  const body = { ...(request as Record<string, unknown>) };
  if (!Array.isArray(body.tools)) return body;
  const tools = body.tools as Array<Record<string, any>>;
  const aggressive = step >= 2;
  body.tools = {
    _compacted: aggressive
      ? 'tools abbreviated (step≥2: names only)'
      : 'tools abbreviated (step1: name + short desc)',
    count: tools.length,
    tools: tools.map((tool) => {
      const fn = tool?.function || tool;
      const name = String(fn?.name || tool?.name || tool?.type || '(unnamed)');
      if (aggressive) return { name };
      const desc = String(fn?.description || tool?.description || '');
      return {
        type: tool?.type || 'function',
        name,
        description: desc.length > 80 ? `${desc.slice(0, 80)}…` : desc,
        parameters: fn?.parameters ? '{…}' : undefined,
      };
    }),
  };
  return body;
}

function resolveTiming(opts?: {
  durationMs?: number;
  startedAtMs?: number;
  endedAtMs?: number;
}): { startedAt?: string; at: string; durationMs?: number; endedAtMs: number } {
  const endedAtMs = opts?.endedAtMs ?? Date.now();
  const durationMs =
    typeof opts?.durationMs === 'number'
      ? Math.max(0, Math.round(opts.durationMs))
      : typeof opts?.startedAtMs === 'number'
        ? Math.max(0, Math.round(endedAtMs - opts.startedAtMs))
        : undefined;
  const startedAtMs =
    typeof opts?.startedAtMs === 'number'
      ? opts.startedAtMs
      : typeof durationMs === 'number'
        ? endedAtMs - durationMs
        : undefined;
  return {
    startedAt: typeof startedAtMs === 'number' ? new Date(startedAtMs).toISOString() : undefined,
    at: new Date(endedAtMs).toISOString(),
    durationMs,
    endedAtMs,
  };
}

/** Create a per-question GPT I/O + timing recorder (writes JSON when flush is called). */
export function createGptCallRecorder(meta: {
  query: string;
  mode: string;
  chatSessionId?: string;
  conversationId?: string;
}): {
  /** Record an Azure Responses / GPT call (request + response + duration). */
  record: (
    label: string,
    request: unknown,
    response?: unknown,
    opts?: {
      durationMs?: number;
      startedAtMs?: number;
      firstTokenMs?: number;
      ok?: boolean;
      error?: string;
      detail?: unknown;
    }
  ) => void;
  /** Record a non-GPT timed phase (Conversation create, Blob, tool, endpoint resolve, …). */
  phase: (input: GptCallPhaseInput) => void;
  setConversationId: (id: string | undefined) => void;
  flush: () => Promise<string | null>;
  snapshot: () => GptCallLogDocument;
} {
  const wallStartedAtMs = Date.now();
  const startedAt = new Date(wallStartedAtMs).toISOString();
  const doc: GptCallLogDocument = {
    version: 2,
    query: meta.query,
    mode: meta.mode,
    chatSessionId: meta.chatSessionId,
    conversationId: meta.conversationId,
    startedAt,
    calls: [],
  };

  const stamp = startedAt.replace(/[:.]/g, '-');
  const sessionPart = (meta.chatSessionId || 'nosession').slice(0, 12);
  const fileName = `${stamp}_${sessionPart}_${slugifyQuery(meta.query)}.json`;
  const dir = resolveLogDir();
  const filePath = path.join(dir, fileName);

  const pushEntry = (entry: Omit<GptCallLogEntry, 'step'>) => {
    doc.calls.push({
      step: doc.calls.length + 1,
      ...entry,
    });
  };

  return {
    record(label, request, response, opts) {
      const step = doc.calls.length + 1;
      const timing = resolveTiming({
        durationMs: opts?.durationMs,
        startedAtMs: opts?.startedAtMs,
      });
      const stringClip = 2000;
      const clippedReq = clipDeepForLog(compactRequestTools(request, step), stringClip);
      pushEntry({
        kind: 'gpt',
        label,
        startedAt: timing.startedAt,
        at: timing.at,
        durationMs: timing.durationMs,
        firstTokenMs:
          typeof opts?.firstTokenMs === 'number'
            ? Math.max(0, Math.round(opts.firstTokenMs))
            : undefined,
        ok: opts?.ok,
        error: opts?.error,
        detail: opts?.detail === undefined ? undefined : clipDeepForLog(opts.detail, stringClip),
        request: clippedReq,
        response: response === undefined ? null : clipDeepForLog(response, stringClip),
      });
    },
    phase(input) {
      const timing = resolveTiming({
        durationMs: input.durationMs,
        startedAtMs: input.startedAtMs,
        endedAtMs: input.endedAtMs,
      });
      pushEntry({
        kind: input.kind || 'timing',
        label: input.label,
        startedAt: timing.startedAt,
        at: timing.at,
        durationMs: timing.durationMs,
        ok: input.ok,
        error: input.error,
        detail:
          input.detail === undefined ? undefined : clipDeepForLog(input.detail, 2000),
      });
    },
    setConversationId(id: string | undefined) {
      if (id) doc.conversationId = id;
    },
    async flush() {
      try {
        const finishedAtMs = Date.now();
        doc.finishedAt = new Date(finishedAtMs).toISOString();
        doc.totalDurationMs = Math.max(0, finishedAtMs - wallStartedAtMs);
        doc.filePath = filePath;
        await fs.promises.mkdir(dir, { recursive: true });
        await fs.promises.writeFile(filePath, JSON.stringify(doc, null, 2), 'utf8');
        console.log(
          `[GptCallLog] wrote ${filePath} (${doc.calls.length} steps, total=${doc.totalDurationMs}ms)`
        );
        return filePath;
      } catch (error) {
        console.warn('[GptCallLog] write failed:', (error as Error).message);
        return null;
      }
    },
    snapshot() {
      return { ...doc, calls: doc.calls.slice() };
    },
  };
}

export type GptCallRecorder = ReturnType<typeof createGptCallRecorder>;
