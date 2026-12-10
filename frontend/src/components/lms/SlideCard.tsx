import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Copy, ImagePlus, Plus, Trash2, X } from 'lucide-react';
import { api } from '../../api/client';
import { DiagramEditor, tidyVisual, type Visual } from './DiagramEditor';

export type { Visual };
/** How one slide looks. Anything left out is decided automatically. */
export interface SlideDesign {
  layout?: string; theme?: string; accent?: string; size?: string; motion?: string;
  subtitle?: string; icons?: string; image_side?: string;
}
export interface SlideData {
  heading: string; points: string[]; table: string[][] | null; narration: string; picture: number | null;
  visual: Visual | null; design?: SlideDesign | null;
}
export interface SlideDraft {
  key: number; heading: string; points: string; table: string; narration: string; picture: number | null;
  visual: Visual | null; design: SlideDesign;
}
export interface Photo { asset_id: number; caption: string; src: string }

export const MAX_POINTS = 10;
export const bullets = (text: string) => text.split('\n').map((l) => l.trim()).filter(Boolean);
/** A table is edited as one row per line, cells separated by "|". */
export const rows = (text: string) => bullets(text).map((l) => l.split('|').map((c) => c.trim()));

export const toDraft = (slide: SlideData, key: number): SlideDraft => ({
  key, heading: slide.heading, narration: slide.narration, picture: slide.picture, visual: slide.visual ?? null,
  design: slide.design ?? {},
  points: slide.points.join('\n'), table: (slide.table ?? []).map((r) => r.join(' | ')).join('\n'),
});
export const fromDraft = (s: SlideDraft): SlideData => ({
  heading: s.heading, points: bullets(s.points), narration: s.narration, picture: s.picture,
  visual: tidyVisual(s.visual), design: s.design,
  table: s.table.trim() ? rows(s.table) : null,
});
export const blankDraft = (key: number): SlideDraft =>
  ({ key, heading: '', points: '', table: '', narration: '', picture: null, visual: null, design: {} });
export const copyDraft = (slide: SlideDraft, key: number): SlideDraft => ({ ...structuredClone(slide), key });

const LAYOUTS: [string, string][] = [
  ['', 'Automatic'], ['section', 'Section title'], ['insight', 'Key insight (1 to 2 bullets)'],
  ['concept', 'Concept list'], ['grid', 'Framework cards (2 to 6)'], ['compare', 'Comparison (2 bullets)'],
  ['process', 'Process steps (2 to 6)'], ['timeline', 'Timeline (2 to 6)'], ['stats', 'Key figures (1 to 4)'],
  ['ecosystem', 'Connected ecosystem (3 to 7)'], ['image', 'Picture and text'],
];

interface Preview { screens: string[]; layout: string; note: string }

/** One slide drawn by the same code that draws the video, redrawn shortly after each edit. */
export function SlidePreview({ slide, courseTitle, lessonTitle, counter, previous = '', brand, onLayout }: {
  slide: SlideDraft; courseTitle: string; lessonTitle: string; counter: string; previous?: string;
  brand?: object; onLayout?: (layout: string) => void;
}) {
  const [shown, setShown] = useState<Preview | null>(null);
  const [failed, setFailed] = useState(false);
  const [visible, setVisible] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const report = useRef(onLayout);
  report.current = onLayout;

  // Only draw the slides that are on (or near) the screen.
  useEffect(() => {
    const node = box.current;
    if (!node || visible) return undefined;
    const observer = new IntersectionObserver(
      (entries) => { if (entries.some((e) => e.isIntersecting)) setVisible(true); }, { rootMargin: '400px' });
    observer.observe(node);
    return () => observer.disconnect();
  }, [visible]);

  const data = fromDraft(slide);
  const request = JSON.stringify({
    slide: { heading: data.heading, points: data.points.slice(0, 20), table: data.table, visual: data.visual,
             picture: data.picture, design: data.design },
    course_title: courseTitle, lesson_title: lessonTitle, counter, previous, brand,
  });
  useEffect(() => {
    if (!visible) return undefined;
    let current = true;
    const timer = window.setTimeout(() => {
      api.post<Preview>('/lms/admin/slides/preview', JSON.parse(request)).then((result) => {
        if (!current) return;
        setShown(result); setFailed(false);
        report.current?.(result.layout);
      }).catch(() => { if (current) setFailed(true); });
    }, shown ? 600 : 0);
    return () => { current = false; window.clearTimeout(timer); };
    // `shown` only decides the delay.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request, visible]);

  return (
    <div className="slideprevs" ref={box}>
      {shown ? shown.screens.map((src, n) => (
        <img key={n} className="slideprevs__img" src={src}
             alt={`Preview of ${slide.heading || 'this slide'}${shown.screens.length > 1 ? `, screen ${n + 1}` : ''}`} />
      )) : <div className="slideprevs__wait small muted">{failed ? '' : 'Drawing the preview...'}</div>}
      {shown?.note && <p className="small muted" role="status">{shown.note}</p>}
      {failed && <p className="small muted">The preview could not be drawn. Your edits are not affected.</p>}
    </div>
  );
}

function Look({ slide, id, onChange }: {
  slide: SlideDraft; id: string; onChange: (design: SlideDesign) => void;
}) {
  const design = slide.design;
  const set = (key: keyof SlideDesign, value: string) => {
    const next = { ...design, [key]: value };
    if (!value) delete next[key];
    onChange(next);
  };
  const choose = (key: keyof SlideDesign, label: string, options: [string, string][]) => (
    <div className="field">
      <label htmlFor={`${id}-${key}`}>{label}</label>
      <select id={`${id}-${key}`} value={design[key] ?? ''} onChange={(e) => set(key, e.target.value)}>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </div>
  );
  return (
    <details className="slideedit__look">
      <summary>Layout, colours and animation{Object.keys(design).length > 0 ? ' (customised)' : ''}</summary>
      <div className="slideedit__lookgrid">
        {choose('layout', 'Layout for the bullet points', LAYOUTS)}
        {choose('theme', 'Background', [['', 'Automatic'], ['dark', 'Dark'], ['light', 'Light']])}
        {choose('size', 'Text size', [['small', 'Smaller'], ['', 'Standard'], ['large', 'Larger']])}
        {choose('motion', 'Animation', [['', 'Parts appear with the narration'], ['still', 'No animation']])}
        {choose('icons', 'Icons', [['', 'Shown'], ['off', 'Hidden']])}
        {choose('image_side', 'Photo position', [['', 'Right'], ['left', 'Left']])}
        <div className="field">
          <label htmlFor={`${id}-accent`}>Highlight colour</label>
          <div className="slideedit__photo">
            <input id={`${id}-accent`} type="color" value={design.accent ?? '#E21A22'}
                   onChange={(e) => set('accent', e.target.value.toUpperCase())} />
            {design.accent
              ? <button type="button" className="btn btn--outline btn--compact" onClick={() => set('accent', '')}>
                  Use company colour
                </button>
              : <span className="small muted">Company colour</span>}
          </div>
        </div>
        <div className="field">
          <label htmlFor={`${id}-sub`}>Subtitle (optional)</label>
          <input id={`${id}-sub`} maxLength={120} value={design.subtitle ?? ''}
                 onChange={(e) => set('subtitle', e.target.value)} />
        </div>
      </div>
    </details>
  );
}

/** Edit one slide: its words, diagram, table, photo, look and what the narrator says. */
export function SlideCard({ slide, label, courseTitle, lessonTitle, counter, previous, onLayout, photos,
                            uploading, onChange, onMove, onAdd, onDuplicate, onDelete, onAttach, canUp,
                            canDown, canDelete = true }: {
  slide: SlideDraft; label: string; courseTitle: string; lessonTitle: string; counter: string;
  previous?: string; onLayout?: (layout: string) => void;
  photos: Photo[]; uploading: boolean; onChange: (patch: Partial<SlideDraft>) => void;
  onMove: (by: number) => void; onAdd: () => void; onDuplicate: () => void; onDelete: () => void;
  onAttach: () => void; canUp: boolean; canDown: boolean; canDelete?: boolean;
}) {
  const id = `slide-${slide.key}`;
  return (
    <section className="slideedit" aria-label={label}>
      <div className="slideedit__head">
        <strong>{label}</strong>
        <button type="button" className="icon-btn" aria-label={`Move ${label.toLowerCase()} up`}
                disabled={!canUp} onClick={() => onMove(-1)}><ChevronUp size={16} /></button>
        <button type="button" className="icon-btn" aria-label={`Move ${label.toLowerCase()} down`}
                disabled={!canDown} onClick={() => onMove(1)}><ChevronDown size={16} /></button>
        <button type="button" className="icon-btn" aria-label={`Duplicate ${label.toLowerCase()}`}
                title="Duplicate slide" onClick={onDuplicate}><Copy size={15} /></button>
        <button type="button" className="icon-btn" aria-label={`Add a slide after ${label.toLowerCase()}`}
                title="Add a slide" onClick={onAdd}><Plus size={16} /></button>
        <button type="button" className="icon-btn" aria-label={`Delete ${label.toLowerCase()}`}
                title="Delete slide" disabled={!canDelete} onClick={onDelete}><Trash2 size={16} /></button>
      </div>
      <div className="slideedit__body">
        <div className="slideedit__preview">
          <SlidePreview slide={slide} courseTitle={courseTitle} lessonTitle={lessonTitle} counter={counter}
                        previous={previous} onLayout={onLayout} />
        </div>
        <div>
          <div className="field">
            <label htmlFor={`${id}-h`}>Heading</label>
            <input id={`${id}-h`} value={slide.heading} maxLength={90}
                   onChange={(e) => onChange({ heading: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-p`}>Bullet points, one per line</label>
            <textarea id={`${id}-p`} rows={4} value={slide.points}
                      onChange={(e) => onChange({ points: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-n`}>What the narrator says on this slide</label>
            <textarea id={`${id}-n`} rows={4} value={slide.narration}
                      onChange={(e) => onChange({ narration: e.target.value })} />
          </div>
          <DiagramEditor visual={slide.visual} id={id} onChange={(visual) => onChange({ visual })} />
          <div className="field">
            <label htmlFor={`${id}-t`}>Table (optional): one row per line, cells separated by |</label>
            <textarea id={`${id}-t`} rows={slide.table ? 5 : 1} value={slide.table}
                      onChange={(e) => onChange({ table: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-i`}>Photo</label>
            <div className="slideedit__photo">
              <button type="button" className="btn btn--outline btn--compact" disabled={uploading}
                      onClick={onAttach}>
                <ImagePlus size={14} /> {uploading ? 'Attaching...'
                  : slide.picture ? 'Replace photo' : 'Attach photo'}
              </button>
              {photos.length > 0 && (
                <select id={`${id}-i`} value={slide.picture ?? ''}
                        onChange={(e) => onChange({ picture: Number(e.target.value) || null })}>
                  <option value="">No photo</option>
                  {photos.map((p) => <option key={p.asset_id} value={p.asset_id}>{p.caption}</option>)}
                </select>
              )}
              {slide.picture !== null && (
                <button type="button" className="icon-btn" aria-label={`Remove the photo from ${label.toLowerCase()}`}
                        onClick={() => onChange({ picture: null })}><X size={16} /></button>
              )}
            </div>
          </div>
          <Look slide={slide} id={id} onChange={(design) => onChange({ design })} />
        </div>
      </div>
    </section>
  );
}
