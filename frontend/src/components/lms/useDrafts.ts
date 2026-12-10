import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api } from '../../api/client';

export interface AiDraft<R = Record<string, unknown>> {
  id: number; lesson_id: number; lesson_title: string; kind: string;
  status: 'queued' | 'processing' | 'ready' | 'failed' | 'cancelled';
  state: 'kept' | 'discarded' | 'undone' | null; text: string | null; error: string | null; result: R | null;
}

/** The AI's drafts for a course. They are written by the server, so they survive closing or reloading the page. */
export function useDrafts<R>(courseId: number, kind: 'reading' | 'refine') {
  const [drafts, setDrafts] = useState<AiDraft<R>[]>([]);
  const [loaded, setLoaded] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(async () => {
    try {
      const r = await api.get<{ drafts: AiDraft<R>[] }>(`/lms/admin/courses/${courseId}/ai-drafts?kind=${kind}`);
      setDrafts(r.drafts);
    } catch { /* try again on the next poll */ }
    setLoaded(true);
  }, [courseId, kind]);

  useEffect(() => { void load(); }, [load]);
  const writing = drafts.some((d) => d.status === 'queued' || d.status === 'processing');
  useEffect(() => {
    if (!writing) return undefined;
    timer.current = window.setInterval(() => void load(), 4000);
    return () => window.clearInterval(timer.current);
  }, [writing, load]);

  async function queue(lessonIds: number[], text: string) {
    await api.post(`/lms/admin/courses/${courseId}/ai-drafts`, { kind, lesson_ids: lessonIds, text });
    await load();
  }
  async function cancel() { await api.post(`/lms/admin/courses/${courseId}/ai-drafts/cancel?kind=${kind}`, {}); await load(); }
  async function setState(id: number, state: 'kept' | 'discarded' | 'undone') {
    await api.post(`/lms/admin/ai-drafts/${id}/state`, { state });
  }
  return { drafts, loaded, writing, queue, cancel, setState, reload: load };
}

export const errorText = (err: unknown, fallback: string) => (err instanceof ApiError
  ? (Object.values(err.errors)[0] || err.message) : fallback);
