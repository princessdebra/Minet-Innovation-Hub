import { BookOpen, ClipboardCheck, FileText, PlayCircle, Presentation, type LucideIcon } from 'lucide-react';

const META: Record<string, { label: string; Icon: LucideIcon }> = {
  video: { label: 'Video', Icon: PlayCircle },
  slides: { label: 'Slides', Icon: Presentation },
  reading: { label: 'Reading', Icon: BookOpen },
  assessment: { label: 'Quiz', Icon: ClipboardCheck },
  standard: { label: 'Lesson', Icon: FileText },
};

export function lessonTypeMeta(type: string) {
  return META[type] ?? META.standard;
}

/** A small icon and label that says what kind of lesson this is. */
export function LessonTypeBadge({ type }: { type: string }) {
  const { label, Icon } = lessonTypeMeta(type);
  return <span className="typebadge"><Icon size={12} strokeWidth={2.25} /> {label}</span>;
}
