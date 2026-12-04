import { useRef, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { useApp } from '../state/AppContext';
import { HORIZON_DETAILS } from '../data/horizonDetails';
import { Modal } from './Modal';

function HorizonDetail({ detail }: { detail: (typeof HORIZON_DETAILS)[number] }) {
  return (
    <div className="hmodal">
      <span className="hmodal__label">{detail.label}</span>
      <p className="hmodal__q">{detail.question}</p>
      <p>{detail.focus}</p>
      <h4>Purpose</h4>
      <p className="hmodal__purpose">{detail.purpose}</p>
      <h4>Strategic impact</h4>
      <p>{detail.impact}</p>
      {detail.example && (
        <>
          <h4>Example strategic initiative</h4>
          <p><strong>{detail.example.initiative}</strong></p>
          <h4>Example success measure</h4>
          <p><strong>{detail.example.measure}</strong></p>
        </>
      )}
    </div>
  );
}

export function PortfolioHorizons() {
  const { reference } = useApp();
  const [pinned, setPinned] = useState<number | null>(null);   // opened by a click: stays until closed
  const [hovered, setHovered] = useState<number | null>(null); // opened by hover: closes when the cursor leaves
  const timer = useRef<number>();
  const hoverOpen = (i: number) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setHovered(i), 150); };
  const hoverClose = () => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setHovered(null), 120); };
  const pinnedDetail = pinned !== null ? HORIZON_DETAILS[pinned] : undefined;
  const last = reference.horizons.length - 1;
  return (
    <section className="card portfolio">
      <div className="portfolio__head">
        <h2>Our strategic Innovation Portfolio</h2>
      </div>
      <div className="portfolio__grid">
        {reference.horizons.map((h, i) => (
          <div key={h.id} className="portfolio__cell" onMouseEnter={() => hoverOpen(i)} onMouseLeave={hoverClose}>
            <button type="button" className="portfolio__item" onClick={() => { setHovered(null); setPinned(i); }}
                    onFocus={() => setHovered(i)} onBlur={() => setHovered(null)}
                    aria-haspopup="dialog">
              <strong>{h.name}<ChevronRight size={14} /></strong>
              <span>{h.description.replace(/'s business/, "'s business")}</span>
            </button>
            {hovered === i && HORIZON_DETAILS[i] && (
              <div className={`portfolio__pop card ${i === last ? 'portfolio__pop--right' : ''}`} role="tooltip">
                <HorizonDetail detail={HORIZON_DETAILS[i]} />
              </div>
            )}
          </div>
        ))}
      </div>
      <p className="small muted portfolio__note">
        These strategic horizons guide our innovation portfolio, not individual employee targets or rigid quotas. Hover over a horizon to read more, or select it to open the full details.
      </p>
      {pinnedDetail && (
        <Modal title={pinnedDetail.title} onClose={() => setPinned(null)}>
          <HorizonDetail detail={pinnedDetail} />
        </Modal>
      )}
    </section>
  );
}
