import { Link } from 'react-router-dom';
import LegalLayout from '../components/LegalLayout';
import { ABUSE_EMAIL } from '../data/legal';

// Starter text, not legal advice — needs review by a lawyer before it is relied on.
// The processors listed below are the third parties the backend actually talks to
// (Google/GitHub OAuth, an SMTP email provider, Stripe). Update this page when that
// list changes.

export default function PrivacyPage() {
  return (
    <LegalLayout
      title="Privacy Policy"
      description="What FileLinker stores about you and your uploads, why, how long we keep it, and who processes it on our behalf."
      path="/privacy"
    >
      <p>
        This policy explains what information FileLinker collects, why, and what you can do
        about it. It applies together with our <Link to="/terms">Terms of Service</Link>.
      </p>

      <h2>1. What we store</h2>
      <ul>
        <li><strong>Account:</strong> your email address and a hash of your password (never the password itself). If you sign in with Google or GitHub, the email address that provider shares with us.</li>
        <li><strong>Files:</strong> the files you upload, their names, sizes, upload time, expiry and an optional link password (stored hashed).</li>
        <li><strong>Upload records:</strong> for every upload or replacement, the IP address and browser user agent it came from, the account (if any), and which version of the terms was accepted.</li>
        <li><strong>Terms acceptance:</strong> for accounts, the version of the terms you accepted, when, and from which IP address.</li>
        <li><strong>Reports:</strong> when someone reports a file, the reason and details they give, the reporter&apos;s IP address and user agent, and their email address if they chose to provide it.</li>
        <li><strong>Payments:</strong> if you upgrade, your subscription status and the customer ID our payment processor assigns. Card details are handled by our payment processor and never reach our servers.</li>
      </ul>

      <h2>2. Why we store it</h2>
      <ul>
        <li>to run the service — store your files, serve your links and manage your account;</li>
        <li>to prevent and investigate abuse, such as illegal content, malware and spam;</li>
        <li>to meet our legal obligations, including responding to lawful requests from authorities or rights holders.</li>
      </ul>

      <h2>3. How long we keep it</h2>
      <ul>
        <li><strong>Files:</strong> until they expire, you delete or replace them, or we remove them.</li>
        <li><strong>Upload records:</strong> until the file is deleted, expires or is replaced, plus 90 days.</li>
        <li><strong>Terms acceptance:</strong> for as long as the account exists.</li>
        <li><strong>Reports:</strong> for as long as needed to handle the abuse case.</li>
      </ul>

      <h2>4. Who processes it for us</h2>
      <p>We do not sell your data. We share it only with service providers that help us run FileLinker:</p>
      <ul>
        <li><strong>Google and GitHub</strong> — only if you choose to sign in with them;</li>
        <li><strong>our email delivery provider</strong> — to send verification codes and account emails;</li>
        <li><strong>Stripe</strong> — to process payments for paid plans (it receives your account email);</li>
        <li><strong>our hosting provider</strong> — the servers where the service and your files run.</li>
      </ul>
      <p>
        We may also disclose information when the law requires it, as described in the
        Terms of Service.
      </p>

      <h2>5. Your rights</h2>
      <p>
        You can delete your files at any time from <Link to="/files">My files</Link>. To ask
        for a copy of the data we hold about you, or for its deletion,{' '}
        {ABUSE_EMAIL ? (
          <>email <a href={`mailto:${ABUSE_EMAIL}`}>{ABUSE_EMAIL}</a></>
        ) : (
          <>
            open the <strong>Report this file</strong> form on one of your files, choose
            {' '}&ldquo;Something else&rdquo;, describe your request and leave the email address
            on your account so we can reply
          </>
        )}
        . Some records may be kept for the periods above where we need them to prevent
        abuse or meet a legal obligation.
      </p>

      <h2>6. Cookies and local storage</h2>
      <p>
        We use your browser&apos;s local storage to keep you signed in and to remember that you
        accepted the terms. Short-lived cookies are used only while finishing a Google or
        GitHub sign-in. We do not use advertising or tracking cookies.
      </p>

      <h2>7. Changes</h2>
      <p>
        When this policy changes, the date at the top of the page changes with it, and you
        will be asked to accept the new version before your next upload.
      </p>
    </LegalLayout>
  );
}
