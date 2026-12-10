import { useEffect, useRef, useState } from 'react';
import { ImagePlus } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import { Modal } from '../Modal';
import { ErrorMsg, Loading } from '../Bits';
import { SlidePreview, blankDraft } from './SlideCard';

interface Brand {
  primary: string; accent: string; secondary: string; font: string; theme: string; footer: string; logo: string;
}
interface Style { brand: Brand; fonts: { id: string; name: string }[] }

const SAMPLE = { ...blankDraft(0), heading: 'Your heading', points: 'The first point\nThe second point\nThe third point' };
const message = (err: unknown) => (err instanceof ApiError
  ? (Object.values(err.errors)[0] || err.message) : 'Something went wrong.');

/** The company look used by every lesson video: colours, font, background, footer and logo. */
export function VideoStyleModal({ canEdit, onClose }: { canEdit: boolean; onClose: () => void }) {
  const { data, error: loadError } = useApi<Style>('/lms/admin/video-style');
  const [brand, setBrand] = useState<Brand | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [logoVersion, setLogoVersion] = useState(0);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => { if (data && !brand) setBrand(data.brand); }, [data, brand]);

  const set = (patch: Partial<Brand>) => { setBrand((b) => b && { ...b, ...patch }); setSaved(false); };

  async function run(task: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await task(); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  }
  const save = () => run(async () => {
    if (!brand) return;
    const { logo: _logo, ...values } = brand;
    await api.put('/lms/admin/video-style', values);
    setSaved(true);
  });
  const upload = (file: File) => run(async () => {
    const body = new FormData();
    body.append('file', file);
    const result = await api.upload<Style>('/lms/admin/video-style/logo', body);
    set({ logo: result.brand.logo });
    setLogoVersion((v) => v + 1);
  });
  const removeLogo = () => run(async () => {
    await api.del('/lms/admin/video-style/logo');
    set({ logo: '' });
    setLogoVersion((v) => v + 1);
  });

  const colour = (key: 'primary' | 'accent' | 'secondary', label: string) => brand && (
    <div className="field">
      <label htmlFor={`vs-${key}`}>{label}</label>
      <input id={`vs-${key}`} type="color" value={brand[key]} disabled={!canEdit}
             onChange={(e) => set({ [key]: e.target.value.toUpperCase() })} />
    </div>
  );

  return (
    <Modal title="Video style" onClose={onClose} wide>
      {loadError && <ErrorMsg text={loadError} />}
      {!brand && !loadError && <Loading />}
      {brand && data && (
        <>
          <div className="videostyle">
            <div>
              <div className="videostyle__colours">
                {colour('primary', 'Dark background')}
                {colour('accent', 'Highlight')}
                {colour('secondary', 'Second colour')}
              </div>
              <div className="field">
                <label htmlFor="vs-font">Font</label>
                <select id="vs-font" value={brand.font} disabled={!canEdit}
                        onChange={(e) => set({ font: e.target.value })}>
                  {data.fonts.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="vs-theme">Slide backgrounds</label>
                <select id="vs-theme" value={brand.theme} disabled={!canEdit}
                        onChange={(e) => set({ theme: e.target.value })}>
                  <option value="mixed">Dark and light, by slide type</option>
                  <option value="dark">All dark</option>
                  <option value="light">All light</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="vs-footer">Footer text</label>
                <input id="vs-footer" maxLength={60} value={brand.footer} disabled={!canEdit}
                       onChange={(e) => set({ footer: e.target.value })} />
              </div>
              {canEdit && (
                <div className="field">
                  <label>Logo</label>
                  <div className="slideedit__photo">
                    <button type="button" className="btn btn--outline btn--compact" disabled={busy}
                            onClick={() => fileInput.current?.click()}>
                      <ImagePlus size={14} /> Upload logo
                    </button>
                    {brand.logo && (
                      <button type="button" className="btn btn--outline btn--compact" disabled={busy}
                              onClick={() => void removeLogo()}>Use Minet logo</button>
                    )}
                  </div>
                  <input ref={fileInput} type="file" hidden accept="image/png,image/jpeg,image/webp"
                         onChange={(e) => {
                           const file = e.target.files?.[0]; e.target.value = '';
                           if (file) void upload(file);
                         }} />
                </div>
              )}
            </div>
            <div>
              <SlidePreview key={logoVersion} slide={SAMPLE} courseTitle="Course name" lessonTitle="Lesson name"
                            counter="2 / 8" brand={brand} />
              <p className="small muted">
                Applies to videos built from now on. To restyle an existing course, rebuild its videos.
              </p>
            </div>
          </div>
          {error && <ErrorMsg text={error} />}
          {saved && <p className="small" role="status">Video style saved.</p>}
          <div className="studioform__actions">
            {canEdit && (
              <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void save()}>
                Save style
              </button>
            )}
            <button type="button" className="btn btn--outline" onClick={onClose}>Close</button>
          </div>
        </>
      )}
    </Modal>
  );
}
