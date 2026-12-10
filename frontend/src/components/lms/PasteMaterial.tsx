import { ClipboardEvent, useState } from 'react';
import { ClipboardPaste } from 'lucide-react';
import { ApiError, api } from '../../api/client';
import type { SourceMaterial } from '../../api/lms';
import { ErrorMsg } from '../Bits';

const MAX_CHARS = 147_000;

interface LinkResult {
  url: string; ok: boolean; title: string; error: string;
  chars_found: number; chars_used: number;
}

interface Result { material: SourceMaterial; links: LinkResult[]; characters: number }

const BLOCKS = new Set(['P', 'DIV', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'LI', 'TR', 'TABLE',
  'UL', 'OL', 'BLOCKQUOTE', 'SECTION', 'ARTICLE']);

/** Word and web pages hide addresses behind the text; write each one out after its text. */
function textWithLinks(html: string): string | null {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  if (!doc.querySelector('a[href^="http"]')) return null;
  const read = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) return (node.textContent ?? '').replace(/\s+/g, ' ');
    if (!(node instanceof Element) || ['STYLE', 'SCRIPT', 'TITLE'].includes(node.tagName)) return '';
    if (node.tagName === 'BR') return '\n';
    let text = Array.from(node.childNodes).map(read).join('');
    const href = node.tagName === 'A' ? node.getAttribute('href') ?? '' : '';
    if (/^https?:/i.test(href) && !text.includes(href.replace(/\/$/, ''))) {
      text = text.trim() ? `${text} (${href}) ` : ` ${href} `;
    }
    if (node.tagName === 'TD' || node.tagName === 'TH') return `${text.trim()} | `;
    if (node.tagName === 'LI') return `\n- ${text.trim()}`;
    return BLOCKS.has(node.tagName) ? `\n${text}\n` : text;
  };
  return read(doc.body).replace(/ /g, ' ').replace(/ *\n */g, '\n')
    .replace(/\n{3,}/g, '\n\n').trim();
}

export function PasteMaterial({ courseId, sensitivity, onAdded }: {
  courseId: number; sensitivity: string; onAdded: (material: SourceMaterial, message: string) => void;
}) {
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [readLinks, setReadLinks] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  function paste(event: ClipboardEvent<HTMLTextAreaElement>) {
    const converted = textWithLinks(event.clipboardData.getData('text/html'));
    if (converted === null) return;               // nothing hidden: let the browser paste
    event.preventDefault();
    const { selectionStart, selectionEnd } = event.currentTarget;
    setText(text.slice(0, selectionStart) + converted + text.slice(selectionEnd));
  }

  async function add() {
    setBusy(true); setError(null); setResult(null);
    try {
      const added = await api.post<Result>(`/lms/admin/courses/${courseId}/materials/text`, {
        title: title.trim(), text, sensitivity, read_links: readLinks,
      });
      setResult(added);
      setTitle(''); setText('');
      onAdded(added.material, 'Material added.');
    } catch (err) {
      setError(err instanceof ApiError
        ? (err.errors.text || err.errors.sensitivity || err.message) : 'Could not add the text.');
    } finally {
      setBusy(false);
    }
  }

  const tooLong = text.length > MAX_CHARS;

  return (
    <div className="studioform pastematerial">
      <h3 className="pastematerial__title"><ClipboardPaste size={15} /> Or paste text and links</h3>
      <p className="small muted">
        Paste from Word or a web page, or just a list of links. Links hidden behind words are
        written out. Up to 15 public pages are read; pages that need a sign-in cannot be.
      </p>
      <div className="field">
        <label htmlFor="p-title">Name (optional)</label>
        <input id="p-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)}
               placeholder="e.g. Claims triage notes" />
      </div>
      <div className="field">
        <label htmlFor="p-text">Text and links</label>
        <textarea id="p-text" rows={8} value={text} onPaste={paste}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="Paste your notes here, including the links to read." />
        <span className="small muted">
          {text.length.toLocaleString()} of {MAX_CHARS.toLocaleString()} characters
        </span>
      </div>
      <label className="check">
        <input type="checkbox" checked={readLinks} onChange={(e) => setReadLinks(e.target.checked)} />
        <span className="check__box" aria-hidden="true" />
        <span>Read the linked pages and include their text</span>
      </label>
      {error && <ErrorMsg text={error} />}
      <div className="studioform__actions">
        <button type="button" className="btn btn--outline" onClick={() => void add()}
                disabled={busy || !text.trim() || tooLong}>
          {busy ? (readLinks ? 'Reading links...' : 'Adding...') : 'Add as source material'}
        </button>
        {tooLong && <span className="small jobpanel__error">Shorten the text, or add it in two parts.</span>}
      </div>

      {result && (
        <div className="importreport" role="status">
          <p className="small">
            Added <a href={result.material.asset?.url} target="_blank" rel="noreferrer">
              {result.material.asset?.filename}
            </a>. Open it to check what the AI will read.
          </p>
          {result.links.length > 0 && (
            <ul className="importreport__list">
              {result.links.map((link) => (
                <li key={link.url}>
                  <strong>{link.ok ? (link.title || link.url) : link.url}</strong>
                  {' '}&mdash;{' '}
                  {!link.ok ? <span className="jobpanel__error">not read. {link.error}</span>
                    : link.chars_used < link.chars_found
                      ? `shortened to ${Math.round((100 * link.chars_used) / link.chars_found)}% to fit`
                      : 'read in full'}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
