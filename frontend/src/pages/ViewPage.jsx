import React, { useState } from 'react';
import { useParams } from 'react-router-dom';
import styled from 'styled-components';
import FileViewer from '../components/FileViewer';
import ReportFileDialog from '../components/ReportFileDialog';
import Seo from '../components/Seo';

function ViewPage() {
  const { filename } = useParams();
  const [reporting, setReporting] = useState(false);
  return (
    <>
      <Seo
        title="Shared File"
        description="Preview a shared file in FileLinker."
        path={`/view/${filename || ''}`}
        noindex
      />
      <FileViewer filename={filename} />
      {/* Outside FileViewer on purpose: it must stay reachable when the viewer
          shows an error, a password prompt or a removed/expired file. */}
      {filename && (
        <ReportButton type="button" onClick={() => setReporting(true)}>
          Report this file
        </ReportButton>
      )}
      {reporting && (
        <ReportFileDialog shortId={filename} onClose={() => setReporting(false)} />
      )}
    </>
  );
}

const ReportButton = styled.button`
  position: fixed;
  top: 12px;
  right: 12px;
  z-index: 10;
  padding: 6px 12px;
  border: 1px solid rgba(0, 0, 0, 0.12);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.92);
  color: #6d4c41;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);

  &:hover { background: #fff; color: #b71c1c; }
  &:focus-visible { outline: 2px solid rgba(76, 175, 80, 0.6); outline-offset: 2px; }

  @media (prefers-color-scheme: dark) {
    background: rgba(26, 26, 26, 0.92);
    border-color: #2a2a2a;
    color: #d7b9b0;
    &:hover { background: #1a1a1a; color: #ff8a80; }
  }
`;

export default ViewPage;
