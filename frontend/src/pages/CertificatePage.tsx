import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useApi } from '../api/client';
import { formatDate, type CertificateDetail } from '../api/lms';
import { ErrorMsg, Loading } from '../components/Bits';
import { PageHeader } from '../components/PageHeader';
import '../styles/certificate.css';

type Style = 'digital' | 'print';

function learningHours(minutes: number) {
  if (!minutes) return 'Not stated';
  if (minutes < 60) return `${minutes} minutes`;
  const hours = Math.round(minutes / 30) / 2;
  return `${hours} hour${hours === 1 ? '' : 's'}`;
}

export function CertificatePage() {
  const { id } = useParams();
  const { data, error, loading } = useApi<CertificateDetail>(`/lms/certificates/${id}`);
  const [style, setStyle] = useState<Style>('digital');
  const [copied, setCopied] = useState<'yes' | 'failed' | null>(null);

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(data!.verification_url);
      setCopied('yes');
    } catch {
      setCopied('failed');               // no clipboard on plain http: show the link instead
    }
  };

  const picture = `/api/lms/certificates/${id}/png?style=${style}`;

  return (
    <>
      <PageHeader title="Certificate" back={{ to: '/learn/my-learning', label: 'My learning' }} />
      {loading && !data && <Loading />}
      {error && <ErrorMsg text={error} />}
      {data && (
        <div className="certpage">
          <header className="certpage__head">
            <span className="certpage__pill">{data.is_valid ? 'Course completed' : 'Certificate revoked'}</span>
            <h2>{data.is_valid ? 'Your next chapter starts here.' : 'This certificate is no longer valid.'}</h2>
            <p>
              {data.is_valid
                ? `Well done, ${data.recipient_name.split(' ')[0]}. Your achievement is ready to download and share.`
                : 'It can no longer be downloaded or shared. Contact your learning team if you think this is a mistake.'}
            </p>
          </header>

          {data.is_valid && (
            <section className="certpage__work">
              <div className="certpage__preview">
                <img key={style} src={picture} width={1200} height={848}
                     alt={`${style === 'print' ? 'Print-friendly' : 'Digital'} certificate for ${data.recipient_name}, ${data.course_title}`} />
              </div>
              <div className="certpage__actions">
                <h3>Your certificate</h3>
                <p className="certpage__lead">Choose a style for your download.</p>
                <div className="certpage__toggle" role="group" aria-label="Certificate style">
                  {(['digital', 'print'] as const).map((choice) => (
                    <button key={choice} type="button" aria-pressed={style === choice}
                            onClick={() => setStyle(choice)}>
                      {choice === 'digital' ? 'Digital' : 'Print-friendly'}
                    </button>
                  ))}
                </div>
                <p className="certpage__format">A4 landscape &middot; High-resolution export</p>
                <a className="certpage__btn certpage__btn--primary" download
                   href={`/api/lms/certificates/${id}/pdf?style=${style}`}>Download PDF</a>
                <a className="certpage__btn" download href={`${picture}&download=1`}>Download PNG</a>
                <button type="button" className="certpage__btn" onClick={copyLink}>
                  {copied === 'yes' ? 'Link copied' : 'Copy credential link'}
                </button>
                {copied === 'failed' && (
                  <p className="certpage__link">Copy this link: {data.verification_url}</p>
                )}
                <Link className="certpage__view" to={`/verify/${data.verification_code}`}>
                  View credential &rarr;
                </Link>
                <p className="certpage__hint">A shared credential displays your name, course and completion date.</p>
              </div>
            </section>
          )}

          <dl className="certpage__facts">
            <div><dt>Course</dt><dd>{data.course_title}</dd></div>
            <div><dt>Learning hours</dt><dd>{learningHours(data.learning_minutes)}</dd></div>
            <div>
              <dt>Assessment standard</dt>
              <dd>{data.pass_percent ? `${data.pass_percent}% minimum` : 'All lessons completed'}</dd>
            </div>
            <div><dt>Credential ID</dt><dd>{data.certificate_number}<span>{formatDate(data.issued_at)}</span></dd></div>
          </dl>
        </div>
      )}
    </>
  );
}
