import { Link } from 'react-router-dom';
import styled from 'styled-components';
import { ABUSE_EMAIL } from '../data/legal';

/** Site-wide footer: legal links and, when configured, the abuse contact. */
export default function SiteFooter() {
  return (
    <Footer>
      <nav aria-label="Legal">
        <Link to="/terms">Terms of Service</Link>
        <Link to="/privacy">Privacy Policy</Link>
        {ABUSE_EMAIL && (
          <a href={`mailto:${ABUSE_EMAIL}`}>Report abuse: {ABUSE_EMAIL}</a>
        )}
      </nav>
    </Footer>
  );
}

const Footer = styled.footer`
  padding: 20px;
  font-size: 13px;
  color: #6d7b74;

  nav {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 8px 20px;
  }

  a {
    color: inherit;
    text-decoration: none;
    border-radius: 4px;
    overflow-wrap: anywhere;
    &:hover { color: #1f7a55; text-decoration: underline; }
    &:focus-visible { outline: 2px solid rgba(76, 175, 80, 0.5); outline-offset: 2px; }
  }
`;
// #6d7b74 is a mid grey on purpose: the file viewer can switch the body to a
// dark background, and the footer stays readable on both.
