import { Link } from 'react-router-dom';
import styled from 'styled-components';
import Navbar from './Navbar';
import Seo from './Seo';
import { ABUSE_EMAIL, TERMS_VERSION } from '../data/legal';

/**
 * Shared shell for /terms and /privacy: navbar, indexable SEO tags, a title
 * with the "Last updated" line, and the document body.
 *
 * @param {{ title: string, description: string, path: string, children: React.ReactNode }} props
 */
export default function LegalLayout({ title, description, path, children }) {
  return (
    <>
      <Seo title={title} description={description} path={path} />
      <Navbar />
      <Shell>
        <Article>
          <Eyebrow>FileLinker</Eyebrow>
          <h1>{title}</h1>
          <Updated>
            Last updated <time dateTime={TERMS_VERSION}>{TERMS_VERSION}</time>
          </Updated>
          {children}
        </Article>
      </Shell>
    </>
  );
}

/**
 * "email us at … or use the Report button" — or only the Report button when no
 * abuse address is configured. Never renders an invented address.
 */
export function AbuseContact() {
  if (ABUSE_EMAIL) {
    return (
      <>
        email <a href={`mailto:${ABUSE_EMAIL}`}>{ABUSE_EMAIL}</a> or use the
        {' '}<strong>Report this file</strong> button on the file&apos;s page
      </>
    );
  }
  return (
    <>
      use the <strong>Report this file</strong> button shown on every shared
      file&apos;s page
    </>
  );
}

export function LegalLinks() {
  return (
    <p>
      See also: <Link to="/terms">Terms of Service</Link> · <Link to="/privacy">Privacy Policy</Link>
    </p>
  );
}

const Shell = styled.main`
  max-width: 820px;
  margin: 0 auto;
  padding: 40px 20px 64px;
`;

const Article = styled.article`
  padding: 36px;
  border: 1px solid rgba(24, 57, 42, 0.1);
  border-radius: 24px;
  background: rgba(255, 255, 255, 0.85);
  color: #1b2e25;
  line-height: 1.7;

  @media (max-width: 640px) {
    padding: 22px 18px;
    border-radius: 16px;
  }

  h1 {
    margin: 0 0 8px;
    font-size: clamp(2rem, 4vw, 2.8rem);
    line-height: 1.1;
    letter-spacing: -0.03em;
    color: #101b16;
  }

  h2 {
    margin: 32px 0 10px;
    font-size: 1.2rem;
    color: #101b16;
  }

  p, li {
    color: #33473d;
    font-size: 0.98rem;
  }

  ul {
    padding-left: 22px;
    margin: 8px 0;
  }

  li + li { margin-top: 4px; }

  a {
    color: #1f7a55;
    font-weight: 600;
  }
`;

const Eyebrow = styled.p`
  margin: 0 0 12px;
  font-size: 0.82rem;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: #1f7a55;
`;

const Updated = styled.p`
  margin: 0 0 24px;
  font-size: 0.9rem;
  color: #5d7066;
`;
