import { PageHeader } from '../components/PageHeader';
import { CourseCatalog } from '../components/lms/CourseCatalog';

/** The Innovation Academy page: the full course catalogue. */
export function Courses() {
  return (
    <>
      <PageHeader title="Innovation Academy"
                  subtitle="Practical courses built around the challenges and initiatives you are working on."
                  back={{ to: '/learn', label: 'Learn & connect' }} />
      <CourseCatalog />
    </>
  );
}
