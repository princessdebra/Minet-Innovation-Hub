export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return 'Never';
  const d = new Date(iso);
  return d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return 'Not set';
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return 'Never';
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return 'Just now';
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} ${hrs === 1 ? 'hour' : 'hours'} ago`;
  const days = Math.round(hrs / 24);
  if (days < 31) return `${days} ${days === 1 ? 'day' : 'days'} ago`;
  return fmtDate(iso);
}

const LABELS: Record<string, string> = {
  'auth.login': 'Signed in', 'auth.logout': 'Signed out', 'auth.login_failed': 'Failed sign-in',
  'auth.login_blocked': 'Sign-in blocked', 'auth.locked': 'Account locked', 'auth.password_changed': 'Password changed',
  'idea.draft_saved': 'Draft saved', 'idea.submitted': 'Idea submitted', 'idea.resubmitted': 'Idea resubmitted',
  'idea.draft_deleted': 'Draft deleted', 'learning.module_completed': 'Module completed',
  'learning.path_completed': 'Path completed', 'learning.path_reset': 'Path reset',
  'community.joined': 'Joined community', 'community.left': 'Left community', 'mentor.requested': 'Mentor requested',
  'navigation.page_view': 'Page view', 'admin.user_created': 'User created', 'admin.user_updated': 'User updated',
  'admin.user_deactivated': 'User deactivated', 'admin.user_activated': 'User activated',
  'admin.password_reset': 'Password reset', 'admin.activity_exported': 'Activity exported',
  'academy.course_enrolled': 'Enrolled on course', 'academy.lesson_completed': 'Lesson completed',
  'academy.course_completed': 'Course completed', 'academy.assessment_passed': 'Assessment passed',
  'academy.assessment_failed': 'Assessment not passed', 'academy.certificate_earned': 'Certificate earned',
  'academy.certificate_downloaded': 'Certificate downloaded',
  'admin.course_created': 'Course created', 'admin.course_published': 'Course published',
  'admin.course_unpublished': 'Course unpublished', 'admin.course_archived': 'Course archived',
  'admin.material_uploaded': 'Source material uploaded', 'admin.material_deleted': 'Source material deleted',
  'admin.generation_started': 'AI generation started', 'admin.generation_retried': 'AI generation retried',
  'admin.generation_cancelled': 'AI generation cancelled', 'admin.course_imported': 'Course imported',
  'admin.role_changed': 'Role changed', 'admin.account_unlocked': 'Account unlocked',
  'admin.session_revoked': 'Signed out of every device', 'admin.level_changed': 'Level changed',
  'admin.security_exported': 'Security log exported', 'challenge.proposed': 'Challenge proposed',
  'challenge.created': 'Challenge created', 'challenge.approved': 'Challenge approved',
  'challenge.rejected': 'Challenge rejected', 'challenge.updated': 'Challenge edited',
  'admin.certificate_revoked': 'Certificate revoked', 'admin.certificate_reissued': 'Certificate reissued',
};

export const actionLabel = (a: string) => LABELS[a] ?? a;
export const categoryLabel = (c: string) => c.charAt(0).toUpperCase() + c.slice(1);

export const ROLE_LABELS: Record<string, string> = {
  Employee: 'Employee', InnovationAdmin: 'Innovation admin', ITAdmin: 'IT admin', SuperAdmin: 'Super admin',
};
export const roleLabel = (r: string) => ROLE_LABELS[r] ?? r;
export const ROLE_INFO = [
  { value: 'Employee', label: 'Employee', description: 'submits ideas, takes courses and earns certificates' },
  { value: 'InnovationAdmin', label: 'Innovation admin', description: 'creates and publishes content, proposes challenges, promotes levels' },
  { value: 'ITAdmin', label: 'IT admin', description: 'sees sign-ins and password changes, unlocks accounts' },
  { value: 'SuperAdmin', label: 'Super admin', description: 'everything, including users, roles and approvals' },
];
