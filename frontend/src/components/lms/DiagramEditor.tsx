import { ChevronDown, ChevronUp, Plus, Trash2 } from 'lucide-react';

export type VisualType = 'flow' | 'compare' | 'grid' | 'timeline' | 'stats' | 'hub' | 'bars' | 'layers';
export interface VisualItem {
  label: string; note: string; steps: string[]; value: number | null; icon?: string;
}
/** A diagram drawn into the video; see backend/app/media/visuals.py. */
export interface Visual { type: VisualType; unit: string; items: VisualItem[] }

interface Kind {
  name: string; min: number; max: number; item: string;
  label: string; note?: string; steps?: string; value?: boolean; icon?: boolean;
}
const KINDS: Record<VisualType, Kind> = {
  flow: { name: 'Process steps', min: 1, max: 2, item: 'Path', label: 'Path name (optional)', steps: 'Steps, one per line (2 to 6)' },
  compare: { name: 'Side by side comparison', min: 2, max: 2, item: 'Side', label: 'Name', steps: 'Points, one per line (1 to 5)' },
  grid: { name: 'Framework cards', min: 2, max: 6, item: 'Card', label: 'Title', note: 'Description', icon: true },
  timeline: { name: 'Timeline', min: 2, max: 6, item: 'Milestone', label: 'Date or period', note: 'What happened' },
  stats: { name: 'Key figures', min: 1, max: 4, item: 'Figure', label: 'Figure', note: 'What it measures' },
  hub: { name: 'Connected ecosystem', min: 3, max: 7, item: 'Part', label: 'Name', note: 'Role' },
  bars: { name: 'Bar chart', min: 2, max: 6, item: 'Bar', label: 'Name', value: true },
  layers: { name: 'Nested circles', min: 2, max: 5, item: 'Layer', label: 'Name', note: 'Description' },
};
const ICONS = ['shield', 'document', 'chart', 'people', 'phone', 'search', 'money', 'gear', 'clock',
               'link', 'check', 'bulb', 'building', 'alert'];

const blankItem = (): VisualItem => ({ label: '', note: '', steps: [], value: null });
const filled = (steps: string[]) => steps.map((s) => s.trim()).filter(Boolean);

/** Why a diagram could not be drawn yet, or nothing. A half-filled diagram would be dropped on saving. */
export function visualProblem(visual: Visual | null): string {
  if (!visual) return '';
  const kind = KINDS[visual.type];
  if (visual.items.length < kind.min || visual.items.length > kind.max) {
    return `the diagram needs ${kind.min} to ${kind.max} entries`;
  }
  if (visual.type !== 'flow' && visual.items.some((i) => !i.label.trim())) {
    return `every diagram entry needs its "${kind.label.toLowerCase()}"`;
  }
  if (visual.type === 'flow' && visual.items.some((i) => filled(i.steps).length < 2)) {
    return 'each process path needs at least two steps';
  }
  if (visual.type === 'compare' && visual.items.some((i) => !filled(i.steps).length)) {
    return 'each side of the comparison needs at least one point';
  }
  if (visual.type === 'bars' && visual.items.some((i) => i.value === null || Number.isNaN(i.value) || i.value < 0)) {
    return 'every bar needs a number';
  }
  return '';
}

export const tidyVisual = (visual: Visual | null): Visual | null => visual && {
  ...visual, items: visual.items.map((i) => ({ ...i, steps: filled(i.steps) })),
};

/** Keep what the entries already say when the kind of diagram changes. */
function convert(visual: Visual | null, type: VisualType): Visual {
  const kind = KINDS[type];
  let items = (visual?.items ?? []).map((i) => ({ ...i }));
  if (type === 'flow' && visual && !KINDS[visual.type].steps) {
    items = [{ ...blankItem(), steps: items.map((i) => i.label).filter(Boolean) }];
  } else if (visual?.type === 'flow' && !kind.steps) {
    items = items.flatMap((i) => filled(i.steps)).map((step) => ({ ...blankItem(), label: step }));
  }
  items = items.slice(0, kind.max);
  while (items.length < kind.min) items.push(blankItem());
  return { type, unit: visual?.unit ?? '', items };
}

export function DiagramEditor({ visual, id, onChange }: {
  visual: Visual | null; id: string; onChange: (visual: Visual | null) => void;
}) {
  const kind = visual ? KINDS[visual.type] : null;
  const set = (items: VisualItem[]) => visual && onChange({ ...visual, items });
  const patch = (n: number, change: Partial<VisualItem>) =>
    visual && set(visual.items.map((item, i) => (i === n ? { ...item, ...change } : item)));
  const move = (n: number, by: number) => {
    if (!visual) return;
    const items = [...visual.items];
    [items[n], items[n + by]] = [items[n + by], items[n]];
    set(items);
  };

  return (
    <div className="field">
      <label htmlFor={`${id}-d`}>Diagram</label>
      <select id={`${id}-d`} value={visual?.type ?? ''}
              onChange={(e) => {
                const type = e.target.value as VisualType | '';
                if (type) onChange(convert(visual, type));
                else if (window.confirm('Remove the diagram from this slide?')) onChange(null);
              }}>
        <option value="">No diagram</option>
        {(Object.keys(KINDS) as VisualType[]).map((t) => <option key={t} value={t}>{KINDS[t].name}</option>)}
      </select>
      {visual && kind && (
        <div className="diagramedit">
          {visual.type === 'hub' && <p className="small muted">The first entry is the centre.</p>}
          {visual.type === 'bars' && (
            <input aria-label="Unit shown after each number" placeholder="Unit, e.g. %" maxLength={8}
                   value={visual.unit} onChange={(e) => onChange({ ...visual, unit: e.target.value })} />
          )}
          {visual.items.map((item, n) => {
            const name = `${kind.item} ${n + 1}`;
            return (
              <fieldset key={n} className="diagramedit__item">
                <legend>{name}</legend>
                <input aria-label={`${name}: ${kind.label}`} placeholder={kind.label} maxLength={44}
                       value={item.label} onChange={(e) => patch(n, { label: e.target.value })} />
                {kind.note && (
                  <input aria-label={`${name}: ${kind.note}`} placeholder={kind.note} maxLength={90}
                         value={item.note} onChange={(e) => patch(n, { note: e.target.value })} />
                )}
                {kind.steps && (
                  <textarea aria-label={`${name}: ${kind.steps}`} placeholder={kind.steps} rows={4}
                            value={item.steps.join('\n')}
                            onChange={(e) => patch(n, { steps: e.target.value.split('\n') })} />
                )}
                {kind.value && (
                  <input aria-label={`${name}: number`} placeholder="Number" type="number" min={0} step="any"
                         value={item.value ?? ''}
                         onChange={(e) => patch(n, { value: e.target.value === '' ? null : Number(e.target.value) })} />
                )}
                {kind.icon && (
                  <select aria-label={`${name}: icon`} value={item.icon ?? 'auto'}
                          onChange={(e) => patch(n, { icon: e.target.value === 'auto' ? undefined : e.target.value })}>
                    <option value="auto">Icon: automatic</option>
                    <option value="none">No icon</option>
                    {ICONS.map((i) => <option key={i} value={i}>Icon: {i}</option>)}
                  </select>
                )}
                <div className="diagramedit__tools">
                  <button type="button" className="icon-btn" aria-label={`Move ${name} earlier`}
                          disabled={n === 0} onClick={() => move(n, -1)}><ChevronUp size={14} /></button>
                  <button type="button" className="icon-btn" aria-label={`Move ${name} later`}
                          disabled={n === visual.items.length - 1} onClick={() => move(n, 1)}>
                    <ChevronDown size={14} />
                  </button>
                  <button type="button" className="icon-btn" aria-label={`Remove ${name}`}
                          disabled={visual.items.length <= kind.min}
                          onClick={() => set(visual.items.filter((_, i) => i !== n))}><Trash2 size={14} /></button>
                </div>
              </fieldset>
            );
          })}
          {visual.items.length < kind.max && (
            <button type="button" className="btn btn--outline btn--compact"
                    onClick={() => set([...visual.items, blankItem()])}>
              <Plus size={14} /> Add {kind.item.toLowerCase()}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
