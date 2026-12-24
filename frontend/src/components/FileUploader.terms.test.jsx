import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import FileUploader from './FileUploader';
import { getMe, uploadFile } from '../services/api';
import { TERMS_STORAGE_KEY, TERMS_VERSION } from '../data/legal';

const auth = vi.hoisted(() => ({ user: null }));

vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('../services/api', () => ({ uploadFile: vi.fn(), getMe: vi.fn() }));

const CHECKBOX = { name: /i agree to the terms of service/i };
const SERVER_MESSAGE = 'Please accept the Terms of Service to upload.';

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function meWith(version) {
  getMe.mockResolvedValue(json({ terms_version: version }));
}

function renderUploader() {
  const view = render(<MemoryRouter><FileUploader /></MemoryRouter>);
  const select = () => fireEvent.change(view.container.querySelector('#fileInput'), {
    target: { files: [new File(['hi'], 'a.txt', { type: 'text/plain' })] },
  });
  const uploadButton = () => screen.getAllByRole('button', { name: 'Upload' })[0];
  return { ...view, select, uploadButton };
}

beforeEach(() => {
  localStorage.clear();
  auth.user = null;
  uploadFile.mockReset();
  getMe.mockReset();
  uploadFile.mockImplementation(async () => json({ value: 'http://x/view/abc' }));
});

describe('FileUploader terms: anonymous', () => {
  it('shows the checkbox and keeps Upload disabled until it is ticked', () => {
    const { select, uploadButton } = renderUploader();
    select();

    expect(screen.getByRole('checkbox', CHECKBOX)).not.toBeChecked();
    expect(uploadButton()).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox', CHECKBOX));

    expect(uploadButton()).toBeEnabled();
  });

  it('sends terms_version and, once it succeeded, remembers it and shows only the notice', async () => {
    const { select, uploadButton } = renderUploader();
    select();
    fireEvent.click(screen.getByRole('checkbox', CHECKBOX));
    fireEvent.click(uploadButton());

    await screen.findByRole('link', { name: 'http://x/view/abc' });
    expect(uploadFile).toHaveBeenCalledWith(expect.any(File), '', TERMS_VERSION);
    expect(localStorage.getItem(TERMS_STORAGE_KEY)).toBe(TERMS_VERSION);
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.getByText(/by uploading you agree to the/i)).toBeInTheDocument();
  });

  it('starts with only the notice when this version was accepted before, and still sends the field', async () => {
    localStorage.setItem(TERMS_STORAGE_KEY, TERMS_VERSION);
    const { select, uploadButton } = renderUploader();
    select();

    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(uploadButton()).toBeEnabled();
    fireEvent.click(uploadButton());

    await waitFor(() => expect(uploadFile).toHaveBeenCalledWith(expect.any(File), '', TERMS_VERSION));
  });

  it('asks again when the remembered version is stale', () => {
    localStorage.setItem(TERMS_STORAGE_KEY, '2020-01-01');
    renderUploader();

    expect(screen.getByRole('checkbox', CHECKBOX)).toBeInTheDocument();
  });

  it('on 428 clears the remembered acceptance and shows the checkbox with the server message', async () => {
    localStorage.setItem(TERMS_STORAGE_KEY, TERMS_VERSION);
    uploadFile.mockResolvedValue(json({ error: SERVER_MESSAGE }, 428));
    const { select, uploadButton } = renderUploader();
    select();
    fireEvent.click(uploadButton());

    expect(await screen.findByText(SERVER_MESSAGE)).toBeInTheDocument();
    expect(localStorage.getItem(TERMS_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole('checkbox', CHECKBOX)).not.toBeChecked();
    expect(uploadButton()).toBeDisabled();
  });
});

describe('FileUploader terms: signed in', () => {
  it('shows no checkbox and sends no field when the account is on the current version', async () => {
    auth.user = { sub: 'u1', is_paid: false };
    meWith(TERMS_VERSION);
    const { select, uploadButton } = renderUploader();
    select();
    await waitFor(() => expect(getMe).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(uploadButton()).toBeEnabled());

    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    fireEvent.click(uploadButton());

    await waitFor(() => expect(uploadFile).toHaveBeenCalledWith(expect.any(File), '', undefined));
  });

  it('asks an account on an older version, and sends the field once ticked', async () => {
    auth.user = { sub: 'u2', is_paid: false };
    meWith('2020-01-01');
    const { select, uploadButton } = renderUploader();
    select();

    const box = await screen.findByRole('checkbox', CHECKBOX);
    expect(uploadButton()).toBeDisabled();
    fireEvent.click(box);
    fireEvent.click(uploadButton());

    await waitFor(() => expect(uploadFile).toHaveBeenCalledWith(expect.any(File), '', TERMS_VERSION));
    // Accepted on the account now: the box goes away.
    await waitFor(() => expect(screen.queryByRole('checkbox')).not.toBeInTheDocument());
  });

  it('asks an account that never accepted (terms_version null)', async () => {
    auth.user = { sub: 'u3', is_paid: false };
    meWith(null);
    renderUploader();

    expect(await screen.findByRole('checkbox', CHECKBOX)).toBeInTheDocument();
  });
});
