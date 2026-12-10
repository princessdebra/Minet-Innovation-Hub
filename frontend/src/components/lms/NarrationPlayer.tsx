import { useEffect, useRef, useState } from 'react';
import { Headphones, SkipBack, SkipForward } from 'lucide-react';
import type { ContentBlock } from '../../api/lms';

/** What is listed in a lesson. When the lesson has a video, only what the video does not
    already give the learner is listed: its narration is spoken and captioned, and `covers`
    names the text, tables and pictures that are on its slides. A lesson without a video
    keeps everything. */
export function visibleBlocks(blocks: ContentBlock[]): ContentBlock[] {
  if (!blocks.some((b) => b.block_type === 'video')) return blocks;
  const covered = new Set<number>(blocks.flatMap((b) => (
    b.block_type === 'video' && Array.isArray(b.data?.covers) ? b.data.covers as number[] : [])));
  // The transcript stays: it is collapsed under the video and helps anyone who cannot listen.
  return blocks.filter((b) => !isNarration(b) && !covered.has(b.id));
}

/** True for an imported narration clip (OpenMAIC delivers one clip per spoken passage). */
export function isNarration(block: ContentBlock): boolean {
  const v = (block.data || {}).narration;
  return block.block_type === 'audio' && (v === true || v === 'True' || v === 'true');
}

export type LessonItem =
  | { kind: 'block'; block: ContentBlock }
  | { kind: 'narration'; blocks: ContentBlock[] };

/** Collapse each run of consecutive narration clips into one item. */
export function groupNarration(blocks: ContentBlock[]): LessonItem[] {
  const items: LessonItem[] = [];
  for (const block of blocks) {
    const last = items[items.length - 1];
    if (isNarration(block) && typeof block.data?.src === 'string') {
      if (last && last.kind === 'narration') last.blocks.push(block);
      else items.push({ kind: 'narration', blocks: [block] });
    } else {
      items.push({ kind: 'block', block });
    }
  }
  return items;
}

/** One player for a lesson's narration: plays every clip in order. */
export function NarrationPlayer({ blocks, children }: { blocks: ContentBlock[]; children?: React.ReactNode }) {
  const [index, setIndex] = useState(0);
  const autoplay = useRef(false);
  const audio = useRef<HTMLAudioElement>(null);
  const srcs = blocks.map((b) => String(b.data?.src ?? ''));

  useEffect(() => {
    if (autoplay.current) void audio.current?.play().catch(() => undefined);
  }, [index]);

  const go = (next: number, play: boolean) => {
    autoplay.current = play || !(audio.current?.paused ?? true);
    setIndex(Math.max(0, Math.min(srcs.length - 1, next)));
  };

  return (
    <div className="block narration">
      <div className="narration__head">
        <Headphones size={16} />
        <strong>Narration</strong>
        {srcs.length > 1 && <span className="small muted">Part {index + 1} of {srcs.length}</span>}
        {children}
      </div>
      <audio ref={audio} controls preload="none" src={srcs[index]}
             onEnded={() => { if (index < srcs.length - 1) go(index + 1, true); }} />
      {srcs.length > 1 && (
        <div className="narration__nav">
          <button type="button" className="icon-btn" aria-label="Previous part" disabled={index === 0}
                  onClick={() => go(index - 1, false)}><SkipBack size={15} /></button>
          <div className="narration__bar" aria-hidden="true">
            <span style={{ width: `${((index + 1) / srcs.length) * 100}%` }} />
          </div>
          <button type="button" className="icon-btn" aria-label="Next part" disabled={index === srcs.length - 1}
                  onClick={() => go(index + 1, false)}><SkipForward size={15} /></button>
        </div>
      )}
    </div>
  );
}
