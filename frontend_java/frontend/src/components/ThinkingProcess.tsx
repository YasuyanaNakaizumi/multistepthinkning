import { useEffect, useMemo, useState } from 'react';
import { ThinkingStep } from '../types';
import { CheckCircle2, AlertCircle, Loader2, Circle, ChevronDown, ChevronRight } from 'lucide-react';
import {
  formatReasoningEffortLabel,
  translateStepDescription,
  translateStepTitle,
  useLocale,
} from '../i18n';

export type LiveReasoningSummary = {
  active: boolean;
  /** null = encrypted-only / no summary text; string = visible summary (may be empty while streaming). */
  text: string | null;
};

export type ReasoningHistoryItem = {
  text: string | null;
  /** Insert after this index in the flat steps array (chronological). */
  afterStepIndex?: number;
};

interface ThinkingProcessProps {
  steps: ThinkingStep[];
  /** When true, panel is expanded by default and current step description is shown prominently. */
  live?: boolean;
  /** Completed / retained reasoning parts — shown solidly inside Thinking Process. */
  reasoningHistory?: ReasoningHistoryItem[];
  /** Current live reasoning part (also kept solidly in Process while active). */
  reasoningSummary?: LiveReasoningSummary;
  /** Commentary (phase=commentary) retained in Thinking Process. */
  commentaryHistory?: ReasoningHistoryItem[];
  /** Current live commentary part. */
  commentarySummary?: LiveReasoningSummary;
  sources?: { key: string; label: string }[];
  activeSourceKey?: string;
  onSourceChange?: (key: string) => void;
}

type StepGroup =
  | { type: 'tool'; parent: ThinkingStep; children: ThinkingStep[]; key: string; startIndex: number; endIndex: number }
  | { type: 'solo'; step: ThinkingStep; key: string; startIndex: number; endIndex: number };

type SideKind = 'reasoning' | 'commentary';

type TimelineEntry =
  | { type: 'group'; group: StepGroup; key: string }
  | { type: 'side'; kind: SideKind; text: string | null; live?: boolean; key: string };

function formatStepDuration(ms: number | undefined | null): string | null {
  if (typeof ms !== 'number' || !Number.isFinite(ms) || ms < 0) return null;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.round(ms / 1000)}s`;
}

function stepElapsedMs(step: ThinkingStep, now: number): number | undefined {
  if (typeof step.durationMs === 'number' && Number.isFinite(step.durationMs)) {
    return Math.max(0, step.durationMs);
  }
  if (step.status === 'in_progress' && typeof step.startedAtMs === 'number') {
    return Math.max(0, now - step.startedAtMs);
  }
  return undefined;
}

function isToolStep(step: ThinkingStep): boolean {
  return step.kind === 'tool' || /^Tool:\s*/i.test(step.title || '');
}

function toolNameOf(step: ThinkingStep): string {
  return String(step.title || '').replace(/^Tool:\s*/i, '').trim();
}

function isTocPhaseStep(step: ThinkingStep): boolean {
  const t = step.title || '';
  return (
    /^Loading TOC/i.test(t) ||
    /^Loading complete TOC/i.test(t) ||
    /^Loading TOC bookmarks/i.test(t) ||
    /^Main agent selected TOC/i.test(t) ||
    /^Selecting TOC/i.test(t) ||
    t.includes('しおり')
  );
}

function isFetchPhaseStep(step: ThinkingStep): boolean {
  const t = step.title || '';
  return /^Fetching chapter/i.test(t) || t.includes('章テキスト');
}

function isDetailStep(step: ThinkingStep): boolean {
  if (step.kind === 'detail') return true;
  return isTocPhaseStep(step) || isFetchPhaseStep(step);
}

/**
 * Nest detail rows under their tool parent.
 * TOC-load phases that happen inside fetch_chapters_by_paths are lifted out as
 * their own top-level stages so TOC取得 and PATH章取得 stay visually separate.
 */
function groupThinkingSteps(steps: ThinkingStep[]): StepGroup[] {
  const groups: StepGroup[] = [];
  let i = 0;
  while (i < steps.length) {
    const step = steps[i];
    if (isToolStep(step)) {
      const name = toolNameOf(step);
      const isFetchTool = /fetch_chapters/i.test(name);
      const tocLifted: ThinkingStep[] = [];
      const details: ThinkingStep[] = [];
      let j = i + 1;
      while (j < steps.length) {
        const next = steps[j];
        if (isToolStep(next)) break;
        if (next.kind === 'agent' || next.kind === 'answer') break;
        if (/^Agent thinking|^Agent answering|^Generating answer/i.test(next.title || '')) break;
        const sameGroup = Boolean(step.groupId && next.groupId === step.groupId);
        if (!(sameGroup || isDetailStep(next))) break;

        if (isFetchTool && isTocPhaseStep(next)) {
          tocLifted.push(next);
          j += 1;
          continue;
        }
        details.push(next);
        j += 1;
      }

      for (let k = 0; k < tocLifted.length; k++) {
        groups.push({
          type: 'solo',
          step: tocLifted[k],
          key: `toc-${i}-${k}`,
          startIndex: i,
          endIndex: i,
        });
      }
      groups.push({
        type: 'tool',
        parent: step,
        children: details,
        key: `tool-${i}`,
        startIndex: i,
        endIndex: j - 1,
      });
      i = j;
      continue;
    }
    groups.push({ type: 'solo', step, key: `solo-${i}`, startIndex: i, endIndex: i });
    i += 1;
  }
  return groups;
}

function StatusIcon({ status }: { status: ThinkingStep['status'] }) {
  if (status === 'completed') return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
  if (status === 'in_progress') return <Loader2 className="h-4 w-4 text-blue-500 animate-spin" />;
  if (status === 'error') return <AlertCircle className="h-4 w-4 text-red-500" />;
  return <Circle className="h-4 w-4 text-neutral-300" />;
}

function DurationBadge({
  ms,
  pending,
}: {
  ms: number | undefined;
  pending?: boolean;
}) {
  const label = formatStepDuration(ms);
  if (!label) return null;
  return (
    <span
      className={`text-[11px] font-normal tabular-nums shrink-0 ${
        pending ? 'text-blue-500' : 'text-neutral-400'
      }`}
    >
      {label}
    </span>
  );
}

function StepBody({
  step,
  locale,
  t,
  compact,
  now,
}: {
  step: ThinkingStep;
  locale: 'ja' | 'en';
  t: (key: any, params?: Record<string, string | number>) => string;
  compact?: boolean;
  now: number;
}) {
  const description = translateStepDescription(step.description || '', locale);
  const elapsed = stepElapsedMs(step, now);
  return (
    <div className="flex-1 min-w-0">
      <div
        className={`flex flex-wrap items-baseline gap-x-2 gap-y-0.5 ${
          compact ? 'text-xs font-medium' : 'text-sm'
        } ${step.status === 'pending' ? 'text-neutral-400' : 'text-neutral-800'}`}
      >
        <span>{translateStepTitle(step.title, locale)}</span>
        {step.reasoningEffort && (
          <span
            className={`text-[11px] font-normal tabular-nums ${
              step.status === 'pending' ? 'text-neutral-300' : 'text-neutral-400'
            }`}
          >
            {formatReasoningEffortLabel(step.reasoningEffort, t)}
          </span>
        )}
        <DurationBadge ms={elapsed} pending={step.status === 'in_progress'} />
      </div>
      {description && (
        <div
          className={`mt-1 break-words whitespace-pre-wrap leading-relaxed ${
            compact ? 'text-[11px] text-neutral-500' : 'text-xs text-neutral-600'
          }`}
        >
          {description}
        </div>
      )}
      {step.error && (
        <div className="text-xs text-red-600 mt-0.5 break-words">Error: {step.error}</div>
      )}
    </div>
  );
}

function ToolGroupCard({
  parent,
  details,
  locale,
  t,
  defaultOpen,
  now,
}: {
  parent: ThinkingStep;
  details: ThinkingStep[];
  locale: 'ja' | 'en';
  t: (key: any, params?: Record<string, string | number>) => string;
  defaultOpen: boolean;
  now: number;
}) {
  const busy = parent.status === 'in_progress' || details.some((c) => c.status === 'in_progress');
  const [open, setOpen] = useState(defaultOpen || busy);
  const parentDescription = translateStepDescription(parent.description || '', locale);
  const elapsed = stepElapsedMs(parent, now);

  return (
    <li className="px-3 py-2.5">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 shrink-0">
          <StatusIcon status={busy ? 'in_progress' : parent.status} />
        </span>
        <div className="flex-1 min-w-0">
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="w-full flex items-start gap-2 text-left"
          >
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm font-medium text-neutral-800">
                <span>{translateStepTitle(parent.title, locale)}</span>
                <DurationBadge ms={elapsed} pending={busy} />
              </div>
              {parentDescription && (
                <div className="text-xs text-neutral-600 mt-0.5 break-words">{parentDescription}</div>
              )}
              {parent.error && (
                <div className="text-xs text-red-600 mt-0.5 break-words">Error: {parent.error}</div>
              )}
            </div>
            {details.length > 0 && (
              <span className="flex items-center gap-1 text-[11px] text-neutral-400 shrink-0 mt-0.5">
                {t('thinkingSubsteps', { n: details.length })}
                {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              </span>
            )}
          </button>

          {open && details.length > 0 && (
            <ol className="mt-2 ml-1 border-l-2 border-neutral-200 pl-3 space-y-2">
              {details.map((child, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-0.5 shrink-0">
                    <StatusIcon status={child.status} />
                  </span>
                  <StepBody step={child} locale={locale} t={t} compact now={now} />
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </li>
  );
}

function SideNoteRow({
  kind,
  text,
  live,
  t,
}: {
  kind: SideKind;
  text: string | null;
  live?: boolean;
  t: (key: any, params?: Record<string, string | number>) => string;
}) {
  const label = kind === 'commentary' ? t('commentary') : t('reasoningSummary');
  const liveBorder = kind === 'commentary' ? 'border-amber-300' : 'border-blue-300';
  return (
    <li className={`px-3 py-2.5 ${kind === 'commentary' ? 'bg-amber-50/60' : 'bg-neutral-50'}`}>
      <div className="mb-1 text-[10px] font-semibold tracking-wide uppercase text-neutral-500">
        {label}
      </div>
      <div
        className={`text-[13px] leading-relaxed whitespace-pre-wrap break-words text-neutral-700 ${
          live ? `border-l-2 ${liveBorder} pl-2` : ''
        }`}
      >
        {text === null ? (
          <span className="text-neutral-500">{t('reasoningEncryptedOnly')}</span>
        ) : (
          text || <span className="text-neutral-400">…</span>
        )}
      </div>
    </li>
  );
}

type SideItem = {
  kind: SideKind;
  text: string | null;
  live?: boolean;
  afterStepIndex?: number;
  ord: number;
};

/**
 * Interleave reasoning / commentary after the step they were produced during.
 */
function buildTimeline(
  groups: StepGroup[],
  stepCount: number,
  sideItems: SideItem[]
): TimelineEntry[] {
  const anchored = new Map<number, SideItem[]>();
  const unanchored: SideItem[] = [];

  for (const item of sideItems) {
    if (typeof item.afterStepIndex === 'number' && item.afterStepIndex >= 0) {
      const idx = Math.min(item.afterStepIndex, Math.max(0, stepCount - 1));
      const list = anchored.get(idx) || [];
      list.push(item);
      anchored.set(idx, list);
    } else {
      unanchored.push(item);
    }
  }

  const pushSide = (entries: TimelineEntry[], list: SideItem[]) => {
    for (const r of list.sort((a, b) => a.ord - b.ord)) {
      entries.push({
        type: 'side',
        kind: r.kind,
        text: r.text,
        live: r.live,
        key: `${r.kind}-${r.ord}`,
      });
    }
  };

  const entries: TimelineEntry[] = [];
  const emitted = new Set<number>();

  for (const g of groups) {
    entries.push({ type: 'group', group: g, key: g.key });
    for (let i = g.startIndex; i <= g.endIndex; i++) {
      const list = anchored.get(i);
      if (!list) continue;
      emitted.add(i);
      pushSide(entries, list);
    }
  }

  for (const [idx, list] of anchored) {
    if (emitted.has(idx)) continue;
    pushSide(entries, list);
  }
  pushSide(entries, unanchored);

  return entries;
}

function collectSideItems(
  kind: SideKind,
  history: ReasoningHistoryItem[],
  liveSummary: LiveReasoningSummary | undefined,
  live: boolean,
  steps: ThinkingStep[],
  ordBase: number
): SideItem[] {
  const items: SideItem[] = history.map((r, i) => ({
    kind,
    text: r.text,
    afterStepIndex: r.afterStepIndex,
    ord: ordBase + i,
  }));
  if (live && liveSummary?.active) {
    const last = items[items.length - 1];
    if (last && last.text === liveSummary.text) {
      last.live = true;
    } else if (!last || last.text !== liveSummary.text) {
      items.push({
        kind,
        text: liveSummary.text,
        live: true,
        afterStepIndex: Math.max(0, steps.length - 1),
        ord: ordBase + items.length,
      });
    }
  }
  return items;
}

function wallClockTotalMs(steps: ThinkingStep[], now: number): number | undefined {
  if (!steps.length) return undefined;
  let minStart: number | undefined;
  let maxEnd: number | undefined;
  for (const step of steps) {
    if (typeof step.startedAtMs === 'number') {
      minStart = minStart === undefined ? step.startedAtMs : Math.min(minStart, step.startedAtMs);
      const end =
        typeof step.durationMs === 'number'
          ? step.startedAtMs + step.durationMs
          : step.status === 'in_progress'
            ? now
            : step.startedAtMs;
      maxEnd = maxEnd === undefined ? end : Math.max(maxEnd, end);
    }
  }
  if (minStart === undefined || maxEnd === undefined) return undefined;
  return Math.max(0, maxEnd - minStart);
}

export function ThinkingProcess({
  steps,
  live = false,
  reasoningHistory = [],
  reasoningSummary,
  commentaryHistory = [],
  commentarySummary,
  sources = [],
  activeSourceKey,
  onSourceChange,
}: ThinkingProcessProps) {
  const [isOpen, setIsOpen] = useState(true);
  const { locale, t } = useLocale();
  const hasLiveStep = (steps || []).some((s) => s.status === 'in_progress');
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!live || !hasLiveStep) return;
    const id = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(id);
  }, [live, hasLiveStep]);

  const groups = useMemo(() => groupThinkingSteps(steps || []), [steps]);

  const sideItems = useMemo(() => {
    const stepList = steps || [];
    const reasoning = collectSideItems(
      'reasoning',
      reasoningHistory,
      reasoningSummary,
      live,
      stepList,
      0
    );
    const commentary = collectSideItems(
      'commentary',
      commentaryHistory,
      commentarySummary,
      live,
      stepList,
      10000
    );
    return [...reasoning, ...commentary];
  }, [
    reasoningHistory,
    reasoningSummary,
    commentaryHistory,
    commentarySummary,
    live,
    steps,
  ]);

  const timeline = useMemo(
    () => buildTimeline(groups, (steps || []).length, sideItems),
    [groups, steps, sideItems]
  );

  if ((!steps || steps.length === 0) && sideItems.length === 0) return null;

  const completed = (steps || []).filter((s) => s.status === 'completed').length;
  const errored = (steps || []).filter((s) => s.status === 'error').length;
  const current = (steps || []).find((s) => s.status === 'in_progress');

  const activeSourceLabel = sources.find((source) => source.key === activeSourceKey)?.label || '';

  const title = live
    ? current
      ? translateStepTitle(current.title, locale)
      : errored
      ? t('finishedWithErrors')
      : steps && completed === steps.length && steps.length > 0
      ? t('thinkingDone')
      : t('thinking')
    : t('thinkingProcess');

  const visibleTitle = activeSourceLabel ? `${title} · ${activeSourceLabel}` : title;
  const creatingAnswer = live && !current && !errored && !!steps?.length && completed === steps.length;
  const showSideBusy = Boolean(
    live && (reasoningSummary?.active || commentarySummary?.active)
  );
  const totalMs = wallClockTotalMs(steps || [], now);
  const totalLabel = formatStepDuration(totalMs);

  return (
    <div className="border border-neutral-200 rounded-xl bg-white">
      <button
        type="button"
        onClick={() => setIsOpen((v) => !v)}
        className="w-full flex items-center gap-2 px-3 py-2 text-left"
      >
        {live && (current || creatingAnswer || showSideBusy) ? (
          <Loader2 className="h-4 w-4 text-blue-500 animate-spin shrink-0" />
        ) : errored ? (
          <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />
        ) : (
          <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
        )}
        <span className="flex-1 min-w-0 text-sm font-medium text-neutral-800 truncate">
          {visibleTitle}
        </span>
        {totalLabel && (
          <span className="text-[11px] text-neutral-500 tabular-nums shrink-0">
            {t('thinkingTotalTime', { time: totalLabel })}
          </span>
        )}
        <span className="text-[11px] text-neutral-400 tabular-nums shrink-0">
          {t('thinkingStages', { n: groups.length })}
        </span>
        {isOpen ? (
          <ChevronDown className="h-4 w-4 text-neutral-400" />
        ) : (
          <ChevronRight className="h-4 w-4 text-neutral-400" />
        )}
      </button>

      {sources.length > 1 && onSourceChange && (
        <div className="px-3 pb-2 -mt-1 flex flex-wrap gap-2">
          {sources.map((source) => {
            const active = source.key === activeSourceKey;
            return (
              <button
                key={source.key}
                type="button"
                onClick={() => onSourceChange(source.key)}
                className={`rounded-full px-2.5 py-1 text-xs border transition-colors ${
                  active
                    ? 'bg-neutral-900 text-white border-neutral-900'
                    : 'bg-white text-neutral-600 border-neutral-200 hover:bg-neutral-50'
                }`}
              >
                {source.label}
              </button>
            );
          })}
        </div>
      )}

      {live && current?.description && !isOpen && (
        <div className="px-3 pb-2 -mt-1">
          <div className="text-xs text-neutral-600 whitespace-pre-wrap break-words pl-6 max-h-28 overflow-y-auto">
            {translateStepDescription(current.description, locale)}
            {formatStepDuration(stepElapsedMs(current, now)) && (
              <span className="ml-2 text-neutral-400 tabular-nums">
                {formatStepDuration(stepElapsedMs(current, now))}
              </span>
            )}
          </div>
        </div>
      )}

      {isOpen && timeline.length > 0 && (
        <div className="max-h-[min(60vh,28rem)] overflow-y-auto">
          <ol className="border-t border-neutral-200 divide-y divide-neutral-100">
            {timeline.map((entry) =>
              entry.type === 'side' ? (
                <SideNoteRow
                  key={entry.key}
                  kind={entry.kind}
                  text={entry.text}
                  live={entry.live}
                  t={t}
                />
              ) : entry.group.type === 'tool' ? (
                <ToolGroupCard
                  key={entry.key}
                  parent={entry.group.parent}
                  details={entry.group.children}
                  locale={locale}
                  t={t}
                  defaultOpen={live}
                  now={now}
                />
              ) : (
                <li key={entry.key} className="px-3 py-2.5">
                  <div className="flex items-start gap-2">
                    <span className="mt-0.5 shrink-0">
                      <StatusIcon status={entry.group.step.status} />
                    </span>
                    <StepBody step={entry.group.step} locale={locale} t={t} now={now} />
                  </div>
                </li>
              )
            )}
          </ol>
        </div>
      )}
    </div>
  );
}
