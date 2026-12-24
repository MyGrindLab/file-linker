import { useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import styled, { css } from 'styled-components';
import Modal from './Modal';
import { reportFile } from '../services/api';
import { readApiError } from '../utils/apiError';

const DETAILS_MAX = 2000;
const GENERIC = 'Could not send the report. Please try again.';

/** @type {{ value: import('../services/api').ReportReason, label: string }[]} */
const REASONS = [
  { value: 'illegal', label: 'Illegal content' },
  { value: 'sexual', label: 'Sexual or adult content' },
  { value: 'csam', label: 'Child sexual abuse material' },
  { value: 'malware', label: 'Malware or phishing' },
  { value: 'copyright', label: 'Copyright infringement' },
  { value: 'other', label: 'Something else' },
];

/**
 * "Report this file" form. Works for any link the viewer can't open too
 * (expired, deleted, password-protected): the report never needs the file.
 *
 * Mounted only while open, so every opening starts empty.
 *
 * @param {{ shortId: string, onClose: () => void }} props
 */
export default function ReportFileDialog({ shortId, onClose }) {
  const [reason, setReason] = useState('');
  const [details, setDetails] = useState('');
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(false);

  const firstRadioRef = useRef(/** @type {HTMLInputElement|null} */(null));
  const reactId = useId();
  const formId = `report-form-${reactId}`;
  const detailsId = `report-details-${reactId}`;
  const emailId = `report-email-${reactId}`;
  const errorId = `report-error-${reactId}`;

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!reason || busy) return;

    setBusy(true);
    setError('');
    let res;
    try {
      res = await reportFile(shortId, { reason, details, reporter_email: email });
    } catch {
      setBusy(false);
      setError(GENERIC);
      return;
    }
    setBusy(false);
    if (res?.ok) {
      setSent(true);
      return;
    }
    setError(await readApiError(res, GENERIC));
  };

  if (sent) {
    return (
      <Modal
        open
        onClose={onClose}
        title="Report received"
        footer={<PrimaryBtn type="button" onClick={onClose}>Close</PrimaryBtn>}
      >
        <p role="status" style={{ margin: 0 }}>
          Thank you. We review every report and remove content that breaks our{' '}
          <Link to="/terms" target="_blank" rel="noopener noreferrer">Terms of Service</Link>.
        </p>
      </Modal>
    );
  }

  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title="Report this file"
      description="Tell us what is wrong with this file. You don't need an account."
      initialFocusRef={firstRadioRef}
      footer={(
        <>
          <GhostBtn type="button" onClick={onClose} disabled={busy}>Cancel</GhostBtn>
          <PrimaryBtn type="submit" form={formId} disabled={busy || !reason}>
            {busy ? 'Sending…' : 'Send report'}
          </PrimaryBtn>
        </>
      )}
    >
      <form id={formId} onSubmit={handleSubmit} aria-describedby={errorId}>
        <Fieldset disabled={busy}>
          <Legend>Reason</Legend>
          {REASONS.map(({ value, label }, index) => (
            <RadioLabel key={value}>
              <input
                ref={index === 0 ? firstRadioRef : undefined}
                type="radio"
                name="reason"
                value={value}
                checked={reason === value}
                onChange={() => setReason(value)}
                required
              />
              {label}
            </RadioLabel>
          ))}
        </Fieldset>

        <FieldLabel htmlFor={detailsId}>Details (optional)</FieldLabel>
        <TextArea
          id={detailsId}
          value={details}
          onChange={(e) => setDetails(e.target.value)}
          maxLength={DETAILS_MAX}
          rows={4}
          disabled={busy}
          aria-describedby={`${detailsId}-count`}
        />
        <Counter id={`${detailsId}-count`}>{details.length} / {DETAILS_MAX}</Counter>

        <FieldLabel htmlFor={emailId}>Your email (optional)</FieldLabel>
        <Input
          id={emailId}
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="So we can follow up"
          disabled={busy}
        />

        <ErrorRegion id={errorId} role="alert">{error}</ErrorRegion>
      </form>
    </Modal>
  );
}

const focusRing = css`
  &:focus-visible {
    outline: 2px solid rgba(76, 175, 80, 0.5);
    outline-offset: 2px;
  }
`;

const Fieldset = styled.fieldset`
  margin: 0 0 16px;
  padding: 0;
  border: none;
  display: grid;
  gap: 6px;
`;

const Legend = styled.legend`
  margin-bottom: 8px;
  padding: 0;
  font-size: 13px;
  font-weight: 600;
  color: #33473d;
`;

const RadioLabel = styled.label`
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  cursor: pointer;

  input {
    width: 16px;
    height: 16px;
    margin: 0;
    accent-color: #4CAF50;
    ${focusRing}
  }
`;

const FieldLabel = styled.label`
  display: block;
  margin: 12px 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #33473d;
`;

const fieldStyles = css`
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid #d8d8d8;
  border-radius: 8px;
  font: inherit;
  font-size: 14px;
  color: #222;
  background: #fff;

  &:focus {
    outline: none;
    border-color: #4CAF50;
    box-shadow: 0 0 0 2px rgba(76, 175, 80, 0.18);
  }

  &:disabled { color: #888; background: #f5f5f5; }
`;

const TextArea = styled.textarea`
  ${fieldStyles}
  resize: vertical;
  min-height: 88px;
`;

const Input = styled.input`
  ${fieldStyles}
`;

const Counter = styled.p`
  margin: 4px 0 0;
  text-align: right;
  font-size: 12px;
  color: #7e8f87;
`;

const ErrorRegion = styled.p`
  margin: 12px 0 0;
  color: #d32f2f;
  font-size: 13px;
  line-height: 1.5;

  &:empty { margin: 0; }
`;

const PrimaryBtn = styled.button`
  padding: 10px 20px;
  background: #4CAF50;
  color: #fff;
  border: 1px solid transparent;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  font-family: inherit;
  line-height: 1.3;
  cursor: pointer;
  ${focusRing}

  &:hover:not(:disabled) { background: #43a047; }
  &:disabled { background: #ccc; cursor: not-allowed; }
`;

const GhostBtn = styled.button`
  padding: 10px 20px;
  background: none;
  color: #496052;
  border: 1px solid rgba(24, 57, 42, 0.2);
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  font-family: inherit;
  line-height: 1.3;
  cursor: pointer;
  ${focusRing}

  &:hover:not(:disabled) { background: #f5f5f5; }
  &:disabled { color: #aab5af; cursor: not-allowed; }
`;
