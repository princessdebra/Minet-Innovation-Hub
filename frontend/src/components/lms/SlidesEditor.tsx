import { useCallback, useEffect, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { ApiError, api, useApi } from '../../api/client';
import { Modal } from '../Modal';
import { ErrorMsg, Loading } from '../Bits';
import { MAX_POINTS, SlideCard, blankDraft, bullets, copyDraft, fromDraft, toDraft,
         type Photo, type SlideData, type SlideDraft } from './SlideCard';
import { visualProblem } from './DiagramEditor';

/** The slides of a lesson video, each with what the narrator says while it is shown. */
export function SlidesEditor({ lessonId, onClose, onSaved }: {
  lessonId: number; onClose: () => void; onSaved: () => void;
}) {
  const { data, error: loadError } = useApi<{
    slides: SlideData[]; pictures: Photo[]; lesson_title: string; course_title: string;
  }>(`/lms/admin/lessons/${lessonId}/slides`);
  const [slides, setSlides] = useState<SlideDraft[] | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextKey = useRef(1000);
  const [layouts, setLayouts] = useState<Record<number, string>>({});   // by slide key, from the preview
  const [added, setAdded] = useState<Photo[]>([]);          // photos attached in this window
  const [uploading, setUploading] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const attachTo = useRef<number | null>(null);               // slide key

  useEffect(() => {
    if (data && !slides) setSlides(data.slides.map((s, i) => toDraft(s, i)));
  }, [data, slides]);

  const close = useCallback(() => {
    if (!dirty || window.confirm('Close without saving your slide changes?')) onClose();
  }, [dirty, onClose]);

  function change(next: SlideDraft[]) { setSlides(next); setDirty(true); }
  function update(index: number, patch: Partial<SlideDraft>) {
    if (slides) change(slides.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }
  function move(index: number, by: number) {
    if (!slides) return;
    const next = [...slides];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    change(next);
  }
  function insertAfter(index: number) {
    if (!slides) return;
    change([...slides.slice(0, index + 1), blankDraft(nextKey.current++), ...slides.slice(index + 1)]);
  }

  function duplicate(index: number) {
    if (!slides) return;
    change([...slides.slice(0, index + 1), copyDraft(slides[index], nextKey.current++), ...slides.slice(index + 1)]);
  }

  function choosePhoto(key: number) {
    attachTo.current = key;
    fileInput.current?.click();
  }

  async function attach(file: File) {
    const key = attachTo.current;
    if (key === null) return;
    const body = new FormData();
    body.append('file', file);
    setUploading(key); setError(null);
    try {
      const photo = await api.upload<Photo>(`/lms/admin/lessons/${lessonId}/slides/photos`, body);
      setAdded((list) => [...list, photo]);
      setSlides((list) => list && list.map((s) => (s.key === key ? { ...s, picture: photo.asset_id } : s)));
      setDirty(true);
    } catch (err) {
      setError(err instanceof ApiError
        ? (Object.values(err.errors)[0] || err.message) : 'Could not attach the photo.');
    } finally {
      setUploading(null);
    }
  }

  async function save() {
    if (!slides) return;
    const problem = slides.findIndex((s) => !s.heading.trim() || !s.narration.trim()
      || bullets(s.points).length > MAX_POINTS);
    if (problem >= 0) {
      setError(`Slide ${problem + 1} needs a heading, narration and at most ${MAX_POINTS} bullet points.`);
      return;
    }
    const broken = slides.findIndex((s) => visualProblem(s.visual));
    if (broken >= 0) {
      setError(`Slide ${broken + 1}: ${visualProblem(slides[broken].visual)}.`);
      return;
    }
    setBusy(true); setError(null);
    try {
      await api.put(`/lms/admin/lessons/${lessonId}/slides`, { slides: slides.map(fromDraft) });
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError
        ? (Object.values(err.errors)[0] || err.message) : 'Could not save the slides.');
    } finally {
      setBusy(false);
    }
  }

  const photos = [...(data?.pictures ?? []), ...added];

  return (
    <Modal title="Video slides" onClose={close} wide className="modal--slides">
      {loadError && <ErrorMsg text={loadError} />}
      {!slides && !loadError && <Loading />}
      {slides && (
        <>
          <div className="slides__list">
            {slides.map((slide, i) => (
              <SlideCard key={slide.key} slide={slide} label={`Slide ${i + 1} of ${slides.length}`}
                         lessonTitle={data?.lesson_title ?? ''} courseTitle={data?.course_title ?? ''}
                         counter={slides.length > 1 ? `${i + 1} / ${slides.length}` : ''} photos={photos}
                         previous={i > 0 ? layouts[slides[i - 1].key] : ''}
                         onLayout={(layout) => setLayouts((all) => (all[slide.key] === layout
                           ? all : { ...all, [slide.key]: layout }))}
                         onDuplicate={() => duplicate(i)}
                         uploading={uploading === slide.key} onChange={(patch) => update(i, patch)}
                         onMove={(by) => move(i, by)} onAdd={() => insertAfter(i)}
                         onDelete={() => {
                           if (window.confirm(`Delete slide ${i + 1} and its narration?`)) {
                             change(slides.filter((_, n) => n !== i));
                           }
                         }}
                         onAttach={() => choosePhoto(slide.key)}
                         canUp={i > 0} canDown={i < slides.length - 1} canDelete={slides.length > 1} />
            ))}
            <button type="button" className="btn btn--outline btn--compact slides__add"
                    onClick={() => insertAfter(slides.length - 1)}>
              <Plus size={14} /> Add slide
            </button>
          </div>
          <input ref={fileInput} type="file" hidden accept="image/png,image/jpeg,image/webp"
                 onChange={(e) => {
                   const file = e.target.files?.[0]; e.target.value = '';
                   if (file) void attach(file);
                 }} />
          <div className="slides__foot">
            {error && <ErrorMsg text={error} />}
            <div className="studioform__actions">
              <button type="button" className="btn btn--primary" disabled={busy || !dirty || uploading !== null}
                      onClick={() => void save()}>
                {busy ? 'Saving...' : 'Save slides'}
              </button>
              <button type="button" className="btn btn--outline" onClick={close}>Cancel</button>
            </div>
          </div>
        </>
      )}
    </Modal>
  );
}
