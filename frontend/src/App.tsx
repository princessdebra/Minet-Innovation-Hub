import { Notifications } from './pages/Notifications';
import { NotificationPreferences } from './pages/NotificationPreferences';
import { Engagement } from './pages/admin/Engagement';
import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { Home } from './pages/Home';
import { Explore } from './pages/Explore';
import { ChallengeDetail } from './pages/ChallengeDetail';
import { SubmitIdea } from './pages/SubmitIdea';
import { Workspace } from './pages/Workspace';
import { Learn } from './pages/Learn';
import { CourseDetail } from './pages/CourseDetail';
import { LessonPlayer } from './pages/LessonPlayer';
import { AssessmentRunner } from './pages/AssessmentRunner';
import { MyLearning } from './pages/MyLearning';
import { CertificatePage } from './pages/CertificatePage';
import { Knowledge } from './pages/Knowledge';
// import { LibraryCategory } from './pages/LibraryCategory';
import { Leaderboard } from './pages/Leaderboard';
import { Help } from './pages/Help';
import { NotFound } from './pages/NotFound';
import { CourseStudio } from './pages/admin/CourseStudio';
import { CourseEditor } from './pages/admin/CourseEditor';
import { Analytics } from './pages/admin/Analytics';
import { AdminOverview } from './pages/admin/AdminOverview';
import { AdminUsers } from './pages/admin/AdminUsers';
import { AdminUserDetail } from './pages/admin/AdminUserDetail';
import { AdminActivity } from './pages/admin/AdminActivity';
import { AdminIdeas } from './pages/admin/AdminIdeas';
import { AdminSecurity } from './pages/admin/AdminSecurity';
import { AdminLevels } from './pages/admin/AdminLevels';
import { AdminChallenges } from './pages/admin/AdminChallenges';
import { AdminHome } from './pages/admin/AdminHome';
import { RequirePermission } from './components/RequirePermission';

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="explore" element={<Explore />} />
        <Route path="explore/:id" element={<ChallengeDetail />} />
        <Route path="ideas/new" element={<SubmitIdea />} />
        <Route path="workspace" element={<Workspace />} />
        <Route path="learn" element={<Learn />} />
        <Route path="learn/courses" element={<Navigate to="/learn#courses" replace />} />
        <Route path="learn/courses/:id" element={<CourseDetail />} />
        <Route path="learn/lessons/:id" element={<LessonPlayer />} />
        <Route path="learn/assessments/:id" element={<AssessmentRunner />} />
        <Route path="learn/my-learning" element={<MyLearning />} />
        <Route path="learn/certificates/:id" element={<CertificatePage />} />
        <Route path="knowledge" element={<Knowledge />} />
        {/* <Route path="knowledge/library/:slug" element={<LibraryCategory />} /> */}
        <Route path="leaderboard" element={<Leaderboard />} />
        {/* Admin console: each page needs its own permission, so each role sees only its own tabs */}
        <Route path="admin" element={<RequirePermission permission="admin:access"><AdminHome /></RequirePermission>} />
        <Route path="admin/overview" element={<RequirePermission permission="idea:view_all"><AdminOverview /></RequirePermission>} />
        <Route path="admin/users" element={<RequirePermission permission="user:manage"><AdminUsers /></RequirePermission>} />
        <Route path="admin/users/:id" element={<RequirePermission permission="user:manage"><AdminUserDetail /></RequirePermission>} />
        <Route path="admin/activity" element={<RequirePermission permission="activity:view_all"><AdminActivity /></RequirePermission>} />
        <Route path="admin/ideas" element={<RequirePermission permission="idea:view_all"><AdminIdeas /></RequirePermission>} />
        <Route path="admin/security" element={<RequirePermission permission="security:view"><AdminSecurity /></RequirePermission>} />
        <Route path="admin/levels" element={<RequirePermission permission="level:manage"><AdminLevels /></RequirePermission>} />
        <Route path="admin/challenges" element={<RequirePermission permission="challenge:propose"><AdminChallenges /></RequirePermission>} />
        {/* Academy administration: by permission */}
        <Route path="admin/course-studio" element={<RequirePermission permission="course:edit"><CourseStudio /></RequirePermission>} />
        <Route path="admin/course-studio/:id" element={<RequirePermission permission="course:edit"><CourseEditor /></RequirePermission>} />
        <Route path="admin/analytics" element={<RequirePermission permission="analytics:view"><Analytics /></RequirePermission>} />
        <Route path="notifications" element={<Notifications />} />
        <Route path="notifications/preferences" element={<NotificationPreferences />} />
        <Route path="admin/engagement" element={<RequirePermission permission="engagement:manage"><Engagement /></RequirePermission>} />
        <Route path="help" element={<Help />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
