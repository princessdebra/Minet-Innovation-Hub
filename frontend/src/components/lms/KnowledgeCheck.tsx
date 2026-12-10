import { useState } from 'react';
import { CheckCircle2, CircleHelp, RotateCcw, XCircle } from 'lucide-react';
import type { ContentBlock } from '../../api/lms';

interface Option { id: string; text: string }

function options(value: unknown): Option[] {
  if (!Array.isArray(value)) return [];
  return value.filter((o): o is Option => !!o && typeof o.id === 'string' && typeof o.text === 'string');
}

/** True when a knowledge_check block carries its own question, so it can be answered on the page.
    Older imported blocks only carry text and keep showing the "could not convert" notice. */
export function isAnswerable(block: ContentBlock): boolean {
  const d = block.data || {};
  return typeof d.question === 'string' && options(d.options).length >= 2
    && Array.isArray(d.correct) && d.correct.length > 0;
}

/** A practice question inside a lesson. It is not graded and is never saved. */
export function KnowledgeCheck({ block }: { block: ContentBlock }) {
  const d = block.data || {};
  const opts = options(d.options);
  const correct = (d.correct as unknown[]).filter((c): c is string => typeof c === 'string');
  const multiple = correct.length > 1;
  const [picked, setPicked] = useState<string[]>([]);
  const [checked, setChecked] = useState(false);

  const right = checked && picked.length === correct.length && picked.every((p) => correct.includes(p));
  const explanation = typeof d.explanation === 'string' ? d.explanation : '';

  function choose(id: string) {
    if (checked) return;
    setPicked((now) => multiple
      ? (now.includes(id) ? now.filter((x) => x !== id) : [...now, id])
      : [id]);
  }

  return (
    <div className={`kcheck ${checked ? (right ? 'is-right' : 'is-wrong') : ''}`}>
      <div className="kcheck__label"><CircleHelp size={14} /> {block.title || 'Quick check'}</div>
      <p className="kcheck__question">{String(d.question)}</p>
      {multiple && !checked && <p className="kcheck__hint">Choose all that apply.</p>}
      <div className="kcheck__options" role={multiple ? 'group' : 'radiogroup'}>
        {opts.map((o) => {
          const isPicked = picked.includes(o.id);
          const state = !checked ? (isPicked ? 'is-picked' : '')
            : correct.includes(o.id) ? 'is-correct' : isPicked ? 'is-missed' : '';
          return (
            <button key={o.id} type="button" className={`kcheck__option ${state}`} onClick={() => choose(o.id)}
                    role={multiple ? 'checkbox' : 'radio'} aria-checked={isPicked} disabled={checked}>
              <span className={`kcheck__mark ${multiple ? 'is-square' : ''}`} aria-hidden="true" />
              <span>{o.text}</span>
            </button>
          );
        })}
      </div>
      <div className="kcheck__foot">
        {!checked
          ? <button type="button" className="btn btn--primary" disabled={picked.length === 0}
                    onClick={() => setChecked(true)}>Check answer</button>
          : <button type="button" className="btn btn--outline"
                    onClick={() => { setChecked(false); setPicked([]); }}><RotateCcw size={14} /> Try again</button>}
      </div>
      {checked && (
        <div className="kcheck__result" role="status">
          {right ? <CheckCircle2 size={18} /> : <XCircle size={18} />}
          <div>
            <strong>{right ? 'That is right.' : 'Not quite.'}</strong>
            {explanation && <p>{explanation}</p>}
          </div>
        </div>
      )}
    </div>
  );
}
