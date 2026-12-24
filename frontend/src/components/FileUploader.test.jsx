import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import FileUploader from './FileUploader';
import { uploadFile } from '../services/api';

const auth = vi.hoisted(() => ({ user: null }));

vi.mock('../context/AuthContext', () => ({ useAuth: () => auth }));
// Signed-in users are already on the current terms version, so no checkbox for them.
vi.mock('../services/api', async () => {
  const { TERMS_VERSION } = await import('../data/legal');
  return {
    uploadFile: vi.fn(),
    getMe: vi.fn(async () => new Response(JSON.stringify({ terms_version: TERMS_VERSION }))),
  };
});

const MB = 1024 * 1024;

function fileOfSize(bytes) {
  const file = new File(['x'], 'clip.mp4', { type: 'video/mp4' });
  Object.defineProperty(file, 'size', { value: bytes });
  return file;
}

// Anonymous visitors must tick the terms checkbox before Upload is enabled.
function acceptTermsIfAsked() {
  const box = screen.queryByRole('checkbox');
  if (box && !box.checked) fireEvent.click(box);
}

function selectAndUpload(file) {
  const { container } = render(<MemoryRouter><FileUploader /></MemoryRouter>);
  fireEvent.change(container.querySelector('#fileInput'), { target: { files: [file] } });
  acceptTermsIfAsked();
  fireEvent.click(screen.getAllByRole('button', { name: 'Upload' })[0]);
}

beforeEach(() => {
  localStorage.clear();
  uploadFile.mockReset();
  uploadFile.mockImplementation(async () => new Response(JSON.stringify({ value: 'http://x/view/abc' })));
});

describe('FileUploader size limits', () => {
  it.each([
    ['anonymous', null, 10],
    ['free', { is_paid: false }, 10],
    ['paid', { is_paid: true }, 100],
  ])('rejects a file over the %s limit without uploading', async (_tier, user, limit) => {
    auth.user = user;

    selectAndUpload(fileOfSize(limit * MB + 1));

    expect(await screen.findByText(`File exceeds the ${limit} MB limit for your plan.`)).toBeInTheDocument();
    expect(uploadFile).not.toHaveBeenCalled();
  });

  it.each([
    ['anonymous', null, 10],
    ['free', { is_paid: false }, 10],
    ['paid', { is_paid: true }, 100],
  ])('uploads a file exactly at the %s limit and shows the link', async (_tier, user, limit) => {
    auth.user = user;

    selectAndUpload(fileOfSize(limit * MB));

    expect(await screen.findByRole('link', { name: 'http://x/view/abc' })).toBeInTheDocument();
    expect(uploadFile).toHaveBeenCalledOnce();
  });

  it('shows the server error when the upload is refused', async () => {
    auth.user = { is_paid: false };
    uploadFile.mockResolvedValue(new Response(JSON.stringify({ detail: "This file type isn't supported." }), { status: 400 }));

    selectAndUpload(fileOfSize(1));

    expect(await screen.findByText("This file type isn't supported.")).toBeInTheDocument();
  });
});

describe('FileUploader file types', () => {
  const UNSUPPORTED = "This file type isn't supported.";

  it('rejects a chosen .exe without calling the upload API', async () => {
    auth.user = null;
    const file = new File(['MZ'], 'setup.exe', { type: 'application/octet-stream' });

    selectAndUpload(file);

    expect(await screen.findByText(UNSUPPORTED)).toBeInTheDocument();
    expect(uploadFile).not.toHaveBeenCalled();
  });

  it('rejects a dropped .exe without calling the upload API', async () => {
    auth.user = null;
    const { container } = render(<MemoryRouter><FileUploader /></MemoryRouter>);
    const zone = container.querySelector('#fileInput').parentElement;
    const file = new File(['MZ'], 'setup.exe', { type: 'application/octet-stream' });

    fireEvent.drop(zone, { dataTransfer: { files: [file], types: ['Files'] } });
    acceptTermsIfAsked();
    fireEvent.click(screen.getAllByRole('button', { name: 'Upload' })[0]);

    expect(await screen.findByText(UNSUPPORTED)).toBeInTheDocument();
    expect(uploadFile).not.toHaveBeenCalled();
  });

  it('uploads a newly allowed .docx', async () => {
    auth.user = null;
    selectAndUpload(new File(['PK'], 'report.docx'));

    expect(await screen.findByRole('link', { name: 'http://x/view/abc' })).toBeInTheDocument();
    expect(uploadFile).toHaveBeenCalledOnce();
  });
});
