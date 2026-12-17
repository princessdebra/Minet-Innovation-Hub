export type Role = 'Employee' | 'InnovationAdmin' | 'ITAdmin' | 'SuperAdmin';
export type Level = 'Explorer' | 'Associate' | 'Practitioner' | 'Champion';
export interface User {
  id: number; name: string; initials: string; email: string; role: Role; level?: Level;
  permissions?: string[]; must_change_password?: boolean;
}
export interface Horizon { id: number; name: string; description: string; short_description: string }
export interface InnovationType { id: number; name: string; short_description: string }
export interface Stage { id: number; name: string; description: string }
export interface Reference {
  horizons: Horizon[]; innovation_types: InnovationType[]; stages: Stage[]; idea_stages: Stage[];
  sources: string[]; horizon_choices: string[]; mentor_areas: string[];
}

export interface ChallengeCardData {
  approval_status?: 'Approved' | 'Pending' | 'Rejected';
  id: number; title: string; how_might_we: string; source: string; horizon: string; types: string[];
  sponsor: string; status: string; is_illustrative: boolean; is_featured: boolean;
}
export interface RecordCard {
  kind: 'idea' | 'experiment'; key: string; id: number; title: string; stage: string; status: string;
  owner: string; horizon: string | null; types: string[]; next_label: string; next_text: string | null;
  reference_id: string | null; is_draft: boolean;
}
export interface ChallengeDetailData extends ChallengeCardData {
  background: string | null; success_looks_like: string | null;
  my_ideas: RecordCard[]; colleague_idea_count: number;
}
export interface RecordDetail extends RecordCard {
  tag: string; sponsor: string | null; evidence_lines: string[]; resource_decision: string | null;
  review_notes: Record<string, string>; challenge: { id: number; title: string } | null; can_edit: boolean;
  next_decision_date?: string | null;
}
export interface IdeaDetail extends RecordDetail {
  problem: string | null; solution: string | null; expected_value: string | null; evidence: string | null;
  collaborators: string | null; type_ids: number[]; horizon_unsure: boolean;
  feedback?: IdeaFeedback | null; history?: IdeaHistoryItem[];
}
export interface IdeaFeedback { note: string | null; stage: string | null; by: string | null; at: string | null }
export interface IdeaHistoryItem {
  id: number; action: 'submitted' | 'advanced' | 'returned' | 'resubmitted' | 'completed' | 'archived' | 'restored'; note: string | null;
  from_stage: string | null; to_stage: string | null; by: string | null; at: string | null;
}

export interface HomeData {
  user: User;
  tiles: {
    ideas: { count: number; items: { title: string; status: string }[] };
    experiments: { count: number; items: { title: string; status: string }[]; next_review: string | null };
    learning: { percent: number; title: string; in_progress_text: string };
    next_actions: { count: number; items: string[] };
  };
  featured_challenge: ChallengeCardData | null;
  challenge_count: number;
}
export interface LeaderEntry {
  user_id: number; name: string; initials: string; rank: number; value: number; is_me: boolean;
}
export interface LeaderboardData {
  tab: 'learning' | 'ideas'; period: string; column_label: string; entries: LeaderEntry[];
  /** null for accounts that are not ranked (Innovation admins). */
  me: { rank: number; name: string; initials: string; value: number; summary: string } | null;
  total: number; note: string;
}
export interface PathCard {
  id: number; title: string; description: string; section: string; badge: string; footer: string;
  cta: string; percent: number; status: 'not_started' | 'in_progress' | 'completed';
  modules_done: number; modules_total: number; recommended_for: string | null;
}
export interface PathDetailData extends PathCard {
  linked_experiment: { id: number; title: string } | null;
  modules: { id: number; title: string; summary: string | null; minutes: number; done: boolean }[];
}
export interface LearningData {
  continue: PathCard | null; recommended: PathCard[]; next: PathCard[];
  types: InnovationType[]; mentor_areas: string[]; community: { joined: boolean; member_count: number };
}
export interface ImpactData {
  strip: { key: string; label: string; value: number | null }[];
  horizons: { id: number; name: string; headline: string;
    metrics: { id: number; name: string; status: string; evidence_status: string; validated: boolean }[] }[];
  validation: { evidence: string; benefits_owner: string; measurement_period: string; status: string;
    statement: string; validated_count: number; metric_count: number };
  library: { slug: string; title: string; description: string; meta: string; cta: string; count: number }[];
}
export interface SearchResult { type: string; title: string; subtitle: string; path: string }

/* ---------- Admin console ---------- */
export interface RoleInfo { value: Role; label: string; description: string }
export interface AdminUserRow {
  id: number; name: string; initials: string; email: string; role: Role; level?: Level; ad_username?: string | null; is_active: boolean;
  must_change_password: boolean; locked: boolean; created_at: string | null; last_login_at: string | null;
  last_activity_at: string | null; ideas_submitted: number; paths_completed: number;
}
export interface AdminUsersData { items: AdminUserRow[]; roles: RoleInfo[] }
export interface ActivityItem {
  id: number; created_at: string; action: string; category: string; summary: string; entity_type: string | null;
  entity_id: number | null; ip: string | null; actor_email: string | null;
  user: { id: number; name: string; initials: string; email: string } | null;
}
export interface AdminOverviewData {
  stats: {
    users_total: number; users_active: number; admins: number; signed_in_7d: number; never_signed_in: number;
    logins_24h: number; failed_logins_24h: number; ideas_submitted: number; drafts: number; experiments: number;
    paths_completed: number; mentor_requests: number;
    courses_published: number; enrolments: number; certificates_issued: number;
  };
  ideas_by_status: { status: string; count: number }[];
  series: { date: string; logins: number; actions: number }[];
  top_users: { id: number; name: string; initials: string; count: number }[];
  inactive_users: { id: number; name: string; last_login_at: string | null }[];
  inactive_count: number;
  recent: ActivityItem[];
}
export interface AdminUserDetailData {
  user: AdminUserRow; ideas: (RecordCard & { created_at: string | null })[]; experiments: RecordCard[];
  learning: { id: number; title: string; percent: number; status: string }[];
  courses: { id: number; title: string; status: string; percent: number; completed_at: string | null }[];
  certificates: number; mentor_requests: number;
  activity: ActivityItem[];
}
export interface AdminActivityData {
  items: ActivityItem[]; total: number; limit: number; offset: number; categories: string[]; actions: string[];
}
export interface AdminIdeaRow {
  id: number; reference_id: string | null; title: string; status: string; stage: string;
  owner: { id: number; name: string }; horizon: string | null; types: string[]; challenge: string | null;
  created_at: string | null; submitted_at: string | null;
}
export interface AdminIdeaDetail extends IdeaDetail {
  owner_email: string; created_at: string | null; submitted_at: string | null;
  pipeline: string[]; history: IdeaHistoryItem[]; feedback: IdeaFeedback | null;
}

/* ---------- Levels, challenges and security (role features) ---------- */
export interface LevelPerson {
  id: number; name: string; email: string; role: Role; level: Level; next_level: Level | null;
  courses_completed: number; certificates: number; ideas_submitted: number; last_changed: string | null;
}
export interface LevelHistoryItem { from: Level; to: Level; reason: string; time: string; by: string | null }
export interface MyLevel { level: Level; next_level: Level | null; levels: Level[]; history: LevelHistoryItem[] }

export interface ManagedChallenge extends ChallengeCardData {
  approval_status: 'Approved' | 'Pending' | 'Rejected'; review_note: string | null; background: string | null;
  success_looks_like: string | null; created_by: string | null; reviewed_by: string | null;
  reviewed_at: string | null; created_by_id: number | null; opens_at: string | null; closes_at: string | null;
}
export interface ManagedChallenges { items: ManagedChallenge[]; pending_count: number; can_approve: boolean; sources: string[] }

export interface SecurityEvent { id: number; time: string; action: string; summary: string; user: string | null; email: string | null; ip: string | null }
export interface SecurityOverview {
  failed_24h: number; failed_7d: number; signins_24h: number; password_changes_7d: number; active_sessions: number;
  must_change_password: number; recent: SecurityEvent[];
  locked_now: { id: number; name: string; email: string; role: Role; locked_until: string }[];
  noisy_addresses: { ip: string; failures: number }[];
}
export interface SecurityAccount {
  id: number; name: string; email: string; role: Role; is_active: boolean; locked: boolean; locked_until: string | null;
  failed_attempts: number; must_change_password: boolean; last_login_at: string | null; active_sessions: number;
  can_unlock: boolean; can_reset: boolean;
}
