import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Check, Clock } from 'lucide-react';
import { useApi } from '../../api/client';
import { formatMinutes, type CourseDetailResponse } from '../../api/lms';
import { ProgressBar } from '../Bits';
import { lessonTypeMeta } from './lessonType';

/** The whole course beside the lesson: where you are, what is done, what comes next. */
export function LessonOutline({ courseId, currentId, status }: {
  courseId: number; currentId: number; status: string | null | undefined;
}) {
  const { data, reload } = useApi<CourseDetailResponse>(`/lms/courses/${courseId}`);
  // Progress changes while the learner works, so load it again when the lesson or its status changes.
  useEffect(() => { reload(); }, [currentId, status, reload]);
  if (!data) return null;

  const { course, modules, enrollment } = data;
  const lessons = modules.flatMap((m) => m.lessons);
  const done = lessons.filter((l) => l.status === 'completed').length;

  return (
    <aside className="outline" aria-label="Course outline">
      <Link to={`/learn/courses/${course.id}`} className="outline__course">{course.title}</Link>
      <div className="outline__progress">
        <span className="small muted">{done} of {lessons.length} lessons</span>
        <strong>{enrollment?.progress_percent ?? 0}%</strong>
      </div>
      <ProgressBar percent={enrollment?.progress_percent ?? 0} />
      <ol className="outline__modules">
        {modules.map((module, mi) => (
          <li key={module.id}>
            <div className="outline__module">
              <span className="outline__modno">Module {mi + 1}</span>
              <strong>{module.title}</strong>
              {module.estimated_minutes > 0 && (
                <span className="small muted"><Clock size={11} /> {formatMinutes(module.estimated_minutes)}</span>
              )}
            </div>
            <ol className="outline__lessons">
              {module.lessons.map((lesson) => {
                const { Icon, label } = lessonTypeMeta(lesson.lesson_type);
                const isDone = lesson.status === 'completed';
                return (
                  <li key={lesson.id}>
                    <Link to={`/learn/lessons/${lesson.id}`}
                          aria-current={lesson.id === currentId ? 'page' : undefined}
                          className={`outline__lesson ${lesson.id === currentId ? 'is-current' : ''} ${isDone ? 'is-done' : ''}`}>
                      <span className="outline__mark" aria-hidden="true">
                        {isDone ? <Check size={11} strokeWidth={3} /> : <Icon size={12} />}
                      </span>
                      <span className="outline__text">
                        <span>{lesson.title}</span>
                        <em>{label}{lesson.estimated_minutes > 0 && ` · ${formatMinutes(lesson.estimated_minutes)}`}</em>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ol>
          </li>
        ))}
      </ol>
    </aside>
  );
}
