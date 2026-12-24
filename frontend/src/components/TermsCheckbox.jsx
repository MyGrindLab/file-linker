import { useId } from 'react';
import { Link } from 'react-router-dom';
import styled from 'styled-components';

/*
 * Legal links open in a new tab so following one never loses a selected file,
 * a pasted image or a half-filled form.
 */
function TermsLink(props) {
  return <Link {...props} target="_blank" rel="noopener noreferrer" />;
}

const LABELS = {
  upload: (
    <>
      I agree to the <TermsLink to="/terms">Terms of Service</TermsLink> and{' '}
      <TermsLink to="/privacy">Privacy Policy</TermsLink> and confirm I have the right to
      share this file and it contains no illegal or sexually explicit content.
    </>
  ),
  account: (
    <>
      I agree to the <TermsLink to="/terms">Terms of Service</TermsLink> and{' '}
      <TermsLink to="/privacy">Privacy Policy</TermsLink>.
    </>
  ),
};

/**
 * Required "I agree" checkbox with links to /terms and /privacy.
 *
 * @param {{
 *   checked: boolean,
 *   onChange: (checked: boolean) => void,
 *   disabled?: boolean,
 *   required?: boolean,
 *   variant?: 'upload' | 'account',
 * }} props
 */
export default function TermsCheckbox({
  checked,
  onChange,
  disabled = false,
  required = false,
  variant = 'upload',
}) {
  const id = `terms-${useId()}`;
  return (
    <Row>
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        disabled={disabled}
        required={required}
      />
      <label htmlFor={id}>{LABELS[variant] || LABELS.upload}</label>
    </Row>
  );
}

/**
 * The one-line reminder shown instead of the checkbox once it has been accepted,
 * and under the OAuth buttons.
 *
 * @param {{ prefix?: string }} props  e.g. "By uploading" / "By continuing with Google or GitHub"
 */
export function TermsNotice({ prefix = 'By uploading' }) {
  return (
    <Notice>
      {prefix} you agree to the <TermsLink to="/terms">Terms</TermsLink> and{' '}
      <TermsLink to="/privacy">Privacy Policy</TermsLink>.
    </Notice>
  );
}

const Row = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 13px;
  line-height: 1.5;
  color: #33473d;

  input {
    flex-shrink: 0;
    width: 18px;
    height: 18px;
    margin: 1px 0 0;
    accent-color: #4CAF50;
    cursor: pointer;
  }

  input:focus-visible {
    outline: 2px solid rgba(76, 175, 80, 0.5);
    outline-offset: 2px;
  }

  input:disabled { cursor: not-allowed; }

  label { cursor: pointer; }

  a {
    color: #1f7a55;
    font-weight: 600;
  }
`;

const Notice = styled.p`
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: #6d7b74;

  a {
    color: #1f7a55;
    font-weight: 500;
  }
`;
