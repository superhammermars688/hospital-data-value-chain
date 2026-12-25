import type { Metadata } from "next";
import { Callout, Container, PageHeader } from "@/components/ui";
import { mdBlock } from "@/lib/markdown";
import { asset, CODE_PUBLIC, repoFile, SITE } from "@/lib/site";
import data from "@data/methods.json";
import site from "@data/site.json";

export const metadata: Metadata = {
  title: "Data and privacy",
  description: "Every record is synthetic: how the data is made, why it is not personal data, the privacy controls the platform shows anyway, and that the site itself collects nothing.",
};

export default function PrivacyPage() {
  return (
    <>
      <PageHeader
        layer="Data and privacy"
        title="Synthetic by construction"
        lead={<p>
          No real patient, employee, hospital or organisation is in this project. The data is drawn by an algorithm from
          parameters, and the hospital, its departments, regions and insurers are invented. The platform still applies the
          protections European law asks of real health data, so that they can be shown and tested.
        </p>}
      >
        <p className="mt-6 inline-flex items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0 fill-current">
            <path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Zm0 3a.9.9 0 1 1 0 1.8.9.9 0 0 1 0-1.8ZM9.2 11.5H6.8v-1h.7V8.2h-.7v-1h1.7v3.3h.7v1Z" />
          </svg>
          {site.notice}
        </p>
      </PageHeader>

      <Container>
        <div className="grid gap-10 py-12 lg:grid-cols-[1fr_18rem] lg:items-start">
          <article className="prose-doc min-w-0" dangerouslySetInnerHTML={{ __html: mdBlock(data.privacy.markdown) }} />
          <aside className="space-y-4 lg:sticky lg:top-28">
            {CODE_PUBLIC && <Callout title="The full statement">
              This page shows <a className="text-accent underline" href={repoFile(data.privacy.file)}>docs/privacy.md</a> from
              the repository, rendered when the site is built.
            </Callout>}
            <div className="rounded-lg border border-line p-5 text-sm leading-relaxed">
              <p className="font-semibold text-ink">Licences</p>
              <p className="mt-1">
                {CODE_PUBLIC ? `Code under the ${SITE.licenceCode} licence; documents` : "Documents"} and synthetic data under {SITE.licenceContent}. Standards,
                code systems and software by others keep their own terms: see the{" "}
                <a className="text-accent underline" href={CODE_PUBLIC ? repoFile("THIRD_PARTY_NOTICES.md") : asset("/third-party-notices.txt")}>third-party notices</a>.
              </p>
            </div>
            <div className="rounded-lg border border-line p-5 text-sm leading-relaxed">
              <p className="font-semibold text-ink">How it was made</p>
              <p className="mt-1">
                Model design, parameter choices and validation by {SITE.author}. Code and text were written with AI coding
                tools; every result was produced by the model and checked by its tests.
              </p>
            </div>
          </aside>
        </div>
      </Container>
    </>
  );
}
