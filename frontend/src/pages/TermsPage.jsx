import { Link } from 'react-router-dom';
import LegalLayout, { AbuseContact } from '../components/LegalLayout';

// Starter text, not legal advice — needs review by a lawyer before it is relied on.
// TODO(owner): set the governing law / jurisdiction in "Governing law" below once
// the operating entity is established; until then the text stays neutral.

export default function TermsPage() {
  return (
    <LegalLayout
      title="Terms of Service"
      description="The rules for uploading and sharing files on FileLinker: acceptable use, your responsibility for what you upload, and how we handle abuse."
      path="/terms"
    >
      <p>
        These terms govern your use of FileLinker (&quot;the service&quot;, &quot;we&quot;, &quot;us&quot;).
        By uploading a file, creating an account or signing in with Google or GitHub, you
        agree to them and to our <Link to="/privacy">Privacy Policy</Link>. If you do not
        agree, do not use the service.
      </p>

      <h2>1. Acceptable use</h2>
      <p>You must not upload, store or share through the service any content that:</p>
      <ul>
        <li>is illegal where you are, or where we operate;</li>
        <li>
          sexually exploits or abuses children (CSAM) in any form. We have zero tolerance:
          such content is removed, the account is terminated, and we report it to the
          competent authorities;
        </li>
        <li>is intimate or sexual imagery of a person shared without their consent;</li>
        <li>is sexually explicit or otherwise intended for adults only (18+);</li>
        <li>contains malware, viruses, phishing pages or anything designed to harm devices or steal data;</li>
        <li>infringes someone else&apos;s copyright, trademark or other rights;</li>
        <li>harasses, threatens or exposes private information about another person (doxxing).</li>
      </ul>

      <h2>2. Your responsibility for what you upload</h2>
      <p>
        You confirm that you own every file you upload or have the right to share it, and
        that sharing it does not break these terms or any law. You are solely and fully
        responsible for the files you upload and for who you share their links with.
      </p>

      <h2>3. Removal, suspension and disclosure</h2>
      <p>
        We may remove any file, disable any link and suspend or close any account, with or
        without notice, when we believe these terms are being broken or the law requires it.
        When we are lawfully required to, we may disclose information about an upload —
        such as the uploader&apos;s IP address, account details and upload timestamps — to
        law enforcement or to a rights holder.
      </p>

      <h2>4. Reporting abuse and copyright notices</h2>
      <p>
        To report a file that breaks these terms, or to send a copyright notice, <AbuseContact />.
        Please say which link you are reporting and why. Reports can be made without an account.
      </p>

      <h2>5. Accounts and paid plans</h2>
      <p>
        Keep your password safe; you are responsible for activity on your account. Paid
        plans are billed through our payment processor and can be cancelled from your
        account settings. Free links expire after the period shown on the upload page.
      </p>

      <h2>6. No warranty</h2>
      <p>
        The service is provided &quot;as is&quot; and &quot;as available&quot;, without warranties of
        any kind. We do not promise that it will be uninterrupted, error-free, or that files
        will never be lost — keep your own copies of anything important.
      </p>

      <h2>7. Limitation of liability</h2>
      <p>
        To the fullest extent the law allows, we are not liable for any indirect, incidental
        or consequential loss, or for any loss of data, profits or business, arising from
        your use of the service. Our total liability is limited to the amount you paid us in
        the twelve months before the claim.
      </p>

      <h2>8. Indemnity</h2>
      <p>
        You agree to indemnify and hold us harmless from any claim, damage or cost
        (including reasonable legal fees) that arises from the content you upload or from
        your breach of these terms.
      </p>

      <h2>9. Changes to these terms</h2>
      <p>
        We may update these terms. Each update gets a new version date shown at the top of
        this page, and you will be asked to accept the new version before your next upload.
      </p>

      <h2>10. Governing law</h2>
      <p>
        These terms are governed by the laws of the country where the operator of the
        service is established, without regard to its conflict-of-law rules.
      </p>
    </LegalLayout>
  );
}
