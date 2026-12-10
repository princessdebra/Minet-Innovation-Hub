import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, ExternalLink } from 'lucide-react';
import type { ContentBlock } from '../../api/lms';

/** One slide: its text block, and the picture block that follows it in the lesson, if any. */
export interface DeckSlide { block: ContentBlock; image?: ContentBlock }

function str(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/** Slide titles are stored as "3. Three steps"; the viewer shows the number on its own. */
function plainTitle(title: string | null | undefined): string {
  return (title ?? '').replace(/^\s*\d+[.)]\s*/, '').trim();
}

/** A run of slides shown one at a time, with the picture that belongs to each. */
export function SlideDeck({ slides }: { slides: DeckSlide[] }) {
  const [index, setIndex] = useState(0);
  const root = useRef<HTMLElement>(null);
  const bringIntoView = useRef(false);
  const last = slides.length - 1;

  // A tall slide pushes the buttons far down the page. If the top of the viewer is out of sight when the
  // learner moves on, bring it back once the new slide is shown. This is decided at click time, because
  // the page height changes while the new slide and its picture load.
  useEffect(() => {
    if (!bringIntoView.current) return;
    bringIntoView.current = false;
    root.current?.scrollIntoView({ behavior: 'auto', block: 'start' });
  }, [index]);

  const go = (n: number) => {
    const next = Math.max(0, Math.min(last, n));
    if (next === index) return;
    bringIntoView.current = (root.current?.getBoundingClientRect().top ?? 0) < 70;
    setIndex(next);
  };
  const { block, image } = slides[index];
  const html = str(block.data?.html);
  const src = image ? str(image.data?.src) : '';
  const caption = image ? (str(image.data?.caption) || image.title || '') : '';

  function onKey(event: React.KeyboardEvent) {
    if (event.key === 'ArrowRight') { event.preventDefault(); go(index + 1); }
    if (event.key === 'ArrowLeft') { event.preventDefault(); go(index - 1); }
  }

  return (
    <section className="deck" ref={root} tabIndex={0} onKeyDown={onKey} aria-label="Slides. Use the arrow keys to move.">
      <header className="deck__bar">
        <span className="deck__count">Slide {index + 1} of {slides.length}</span>
        <div className="deck__progress" aria-hidden="true">
          <span style={{ width: `${((index + 1) / slides.length) * 100}%` }} />
        </div>
        <div className="deck__arrows">
          <button type="button" aria-label="Previous slide" onClick={() => go(index - 1)} disabled={index === 0}>
            <ChevronLeft size={16} />
          </button>
          <button type="button" aria-label="Next slide" onClick={() => go(index + 1)} disabled={index === last}>
            <ChevronRight size={16} />
          </button>
        </div>
      </header>

      <div className={`deck__stage ${index === 0 && !src ? 'is-cover' : ''}`} key={block.id}>
        <h3 className="deck__title">{plainTitle(block.title)}</h3>
        {html
          ? <div className="deck__body block__html" dangerouslySetInnerHTML={{ __html: html }} />
          : <p className="deck__body">{str(block.data?.text)}</p>}
        {src && (
          <figure className="deck__figure">
            <a href={src} target="_blank" rel="noreferrer" title="Open the picture full size">
              <img src={src} alt={str(image?.data?.alt) || plainTitle(block.title)} />
            </a>
            <figcaption>
              <span>{caption}</span>
              <a href={src} target="_blank" rel="noreferrer">Full size <ExternalLink size={11} /></a>
            </figcaption>
          </figure>
        )}
      </div>

      <footer className="deck__nav">
        <button type="button" className="btn btn--outline" onClick={() => go(index - 1)} disabled={index === 0}>
          <ChevronLeft size={15} /> Back
        </button>
        <div className="deck__dots" role="tablist" aria-label="Slides">
          {slides.map((s, i) => (
            <button key={s.block.id} type="button" role="tab" aria-selected={i === index}
                    aria-label={`Slide ${i + 1}: ${plainTitle(s.block.title)}`}
                    className={`deck__dot ${i === index ? 'is-active' : i < index ? 'is-seen' : ''}`}
                    onClick={() => go(i)} />
          ))}
        </div>
        <button type="button" className={`btn ${index === last ? 'btn--outline' : 'btn--primary'}`}
                onClick={() => go(index + 1)} disabled={index === last}>
          Next <ChevronRight size={15} />
        </button>
      </footer>
    </section>
  );
}
