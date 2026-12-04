import { JsonLd, breadcrumbs, pageMetadata } from "@/lib/seo";
import { TALK } from "@/features/workzap/data";
import { PI } from "@/features/pi/config";
import { PageHero } from "@/features/workzap/ui";
import Link from "next/link";

export const metadata = pageMetadata({
  path: "/privacy",
  title: "Privacy Policy | Workzap",
  description:
    "How Workzap handles information across workzap.ai, nori, pi and our Shopify apps, including data from Shopify and Google Search Console, and how to make a privacy request.",
  siteName: "Workzap",
  brand: "workzap",
});

const UPDATED = "4 December 2026";

export default function Privacy() {
  return (
    <>
      <JsonLd
        data={breadcrumbs([
          { name: "Workzap", path: "/" },
          { name: "Privacy Policy", path: "/privacy" },
        ])}
      />
      <PageHero
        eyebrow="Legal"
        title="Privacy Policy"
        lead={`How Workzap handles information on workzap.ai, in nori, in pi and in our Shopify apps. Last updated ${UPDATED}.`}
      />

      <section className="wz-section" aria-label="Privacy Policy">
        <div className="wz-wrap">
          <div className="wz-legal">
            <h2 className="wz-h3">1. Who we are</h2>
            <p>
              Workzap (“we”, “us”) is a software company. We make nori, a daily
              read for shops and chains, and pi, a WhatsApp agent for people who
              run businesses. We also publish apps for Shopify. This policy
              covers workzap.ai, app.workzap.ai and every product and app we
              run under the Workzap name.
            </p>

            <h2 className="wz-h3">2. What we collect</h2>
            <p>We collect three kinds of information.</p>
            <ul>
              <li>
                <strong>What you give us.</strong> Your name, business name and
                work contact details; what you tell pi on WhatsApp, including
                messages and files you send; and any meeting request or
                enquiry you make.
              </li>
              <li>
                <strong>Business data you connect.</strong> In nori, the sales,
                stock, cash and store records your business loads or connects,
                and photos your team uploads as proof. In a Shopify app, the
                store data the app is allowed to read, which is shown on the
                permissions screen when you install it. In our Google Search
                Console connection, search performance data for the sites you
                choose to connect.
              </li>
              <li>
                <strong>Technical data.</strong> Basic details such as your IP
                address, browser, device and the pages you visit, used to keep
                our sites running and secure.
              </li>
            </ul>

            <h2 className="wz-h3">3. How we use it</h2>
            <ul>
              <li>To provide, support and improve nori, pi and our apps.</li>
              <li>To answer your messages and enquiries.</li>
              <li>To send you messages about the service you use.</li>
              <li>To keep our systems secure and to prevent misuse.</li>
              <li>To meet our legal duties.</li>
            </ul>
            <p>
              We do not sell personal information. We do not use your business
              data for advertising.
            </p>

            <h2 className="wz-h3">4. AI</h2>
            <p>
              pi is an AI and says so in its first message. nori and some of our
              apps use AI to read data and write short summaries. We use outside
              AI services for this and share with them only what is needed to
              produce the answer or summary you asked for.
            </p>

            <h2 className="wz-h3">5. Shopify apps</h2>
            <p>
              Our Shopify apps read store data only through the permissions you
              approve at install, and only to run the app for you. For the
              customers of a store, we act on behalf of the merchant who
              installed the app. We act on Shopify’s customer data request,
              customer data erasure and shop data erasure notices within the time
              Shopify and the law require. When you uninstall an app, we delete
              the store’s data from our systems, other than what the law
              requires us to keep.
            </p>

            <h2 className="wz-h3">6. Google user data</h2>
            <p>
              When you connect Google Search Console, we use the data only to
              show you how your own sites perform in Google Search and to run
              the features you asked for. Workzap’s use and transfer of
              information received from Google APIs adheres to the{" "}
              <a
                href="https://developers.google.com/terms/api-services-user-data-policy"
                rel="noopener noreferrer"
              >
                Google API Services User Data Policy
              </a>
              , including its Limited Use requirements. We do not use Google
              user data for advertising, and we do not sell it. People at
              Workzap read it only with your consent, where needed for security
              or support you asked for, or where the law requires. You can
              disconnect Search Console at any time in your Google account
              settings.
            </p>

            <h2 className="wz-h3">7. WhatsApp</h2>
            <p>
              pi chats with you through WhatsApp’s business platform, and your
              messages travel through WhatsApp under its own terms. WhatsApp is
              a trademark of Meta. Please do not send card numbers, passwords or
              other people’s personal details to pi. pi never needs them.
            </p>

            <h2 className="wz-h3">8. Who we share it with</h2>
            <p>We share information only with:</p>
            <ul>
              <li>
                service providers that help us run our products, such as
                hosting, messaging and AI services, under terms that limit what
                they can do with it;
              </li>
              <li>authorities, when the law requires it;</li>
              <li>
                a buyer, if Workzap is ever sold or merged, who must honour this
                policy;
              </li>
              <li>anyone else, only with your consent.</li>
            </ul>

            <h2 className="wz-h3">9. Where it is processed</h2>
            <p>
              Our service providers may process information in countries other
              than your own. We take reasonable steps to protect it wherever it
              is processed.
            </p>

            <h2 className="wz-h3">10. How long we keep it</h2>
            <p>
              We keep information while you use our products or an app is
              installed, and for as long as needed to give you the service. After
              that we delete or anonymise it, unless the law requires us to keep
              it.
            </p>

            <h2 className="wz-h3">11. Security</h2>
            <p>
              We use reasonable technical and organisational measures to protect
              information, including secure connections and limited access. No
              system is perfectly secure. If something goes wrong that affects
              you, we will tell you as the law requires.
            </p>

            <h2 className="wz-h3">12. Your rights</h2>
            <p>
              Depending on where you live, you may ask to see the information we
              hold about you, correct it, delete it, object to how we use it,
              take a copy of it, or withdraw your consent. If you are a customer
              of a business that uses our apps, please ask that business first.
              We reply to requests within 30 days.
            </p>

            <h2 className="wz-h3">13. Children</h2>
            <p>
              Our products are business tools. They are not for anyone under 18,
              and we do not knowingly collect information from children.
            </p>

            <h2 className="wz-h3">14. Changes to this policy</h2>
            <p>
              We will post any change on this page and update the date at the
              top. If a change is significant, we will tell you in the product or
              by message.
            </p>

            <h2 className="wz-h3">15. Contact us</h2>
            <p>
              For any privacy question or request, message pi on WhatsApp at{" "}
              <strong>{PI.displayNumber}</strong> and say it is a privacy
              request, or use <Link href={TALK}>Talk to pi</Link>. Our privacy
              notice for pi is at <Link href="/pi/privacy">workzap.ai/pi/privacy</Link>.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
