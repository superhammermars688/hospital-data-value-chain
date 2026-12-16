import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Container } from "@/components/ui";
import { DeepDive, Eyebrow, MethodSource, PagerCard, Specialists, StepProgress } from "@/components/story";
import { ANSWERS } from "@/lib/decisions";
import { QUESTIONS, question } from "@/lib/questions";
import { repoFile } from "@/lib/site";
import { q1, q2, q3, q4, q5, q6, q7, q8, type Question } from "../questions";

// One page per management question: the question and its answer, the method in plain words beside
// the picture (below it where the picture is wide), the detail folded for specialists, and the way
// to the neighbouring questions.

const BUILD: Record<string, () => Question> = { d1: q1, d2: q2, d3: q3, d4: q4, d5: q5, d6: q6, d7: q7, d8: q8 };

export const dynamicParams = false;

export function generateStaticParams() {
  return QUESTIONS.map((q) => ({ q: q.key }));
}

export async function generateMetadata({ params }: { params: Promise<{ q: string }> }): Promise<Metadata> {
  const { q } = await params;
  const info = question(q);
  return info ? { title: `D${info.n} ${info.question}`, description: `${ANSWERS[q].value} ${ANSWERS[q].text} Question D${info.n} of the decision layer of a synthetic hospital.` } : {};
}

export default async function QuestionPage({ params }: { params: Promise<{ q: string }> }) {
  const { q } = await params;
  const info = question(q);
  if (!info) notFound();
  const { picture, wide, more } = BUILD[q]();
  const answer = ANSWERS[q];
  const { method } = info;
  const prev = QUESTIONS[info.n - 2], next = QUESTIONS[info.n];
  return (
    <>
      <div className="band text-white">
        <Container className="pb-14 pt-6 sm:pb-16">
          <StepProgress current={5} />
          <Eyebrow dark className="mt-10 sm:mt-14">
            <Link href="/decisions/" className="hover:underline">Step 5 · Decisions</Link> · D{info.n}
          </Eyebrow>
          <h1 className="mt-4 max-w-4xl font-display text-4xl font-semibold leading-[1.1] sm:text-5xl">{info.question}</h1>
          <div className="mt-10 grid max-w-4xl gap-x-8 gap-y-3 border-l border-white/20 pl-5 sm:grid-cols-[auto_1fr] sm:items-center">
            <p className="whitespace-nowrap font-display text-5xl font-semibold text-white tnum">{answer.value}</p>
            <p className="text-lg leading-relaxed text-slate-300">{answer.text}</p>
          </div>
          {answer.also && (
            <p className="mt-6 max-w-4xl leading-relaxed text-slate-300">
              <span className="font-semibold text-white">{answer.also.label}</span> {answer.also.text}
            </p>
          )}
        </Container>
      </div>

      <Container className={wide ? "relative -mt-8" : "pb-4 pt-14"}>
        {wide && <div className="mb-9">{picture}</div>}
        <div className={wide ? "" : "grid gap-x-14 gap-y-10 lg:grid-cols-[21rem_1fr] lg:items-start"}>
          <section aria-labelledby="method-title" className={wide ? "grid gap-x-14 gap-y-4 lg:grid-cols-[16rem_1fr_22rem]" : ""}>
            <div>
              <Eyebrow>The method, in plain words</Eyebrow>
              <h2 id="method-title" className="mt-3 font-display text-[1.75rem] font-semibold leading-tight text-ink">{method.title}</h2>
            </div>
            <p className={`leading-relaxed ${wide ? "" : "mt-4"}`}>{method.text}</p>
            <div className={`border-line text-sm leading-relaxed ${wide ? "lg:border-l lg:pl-6" : "mt-6 border-t pt-4"}`}>
              <MethodSource source={method.source} before={method.before} terms={method.terms} />
            </div>
          </section>
          {!wide && <div className="min-w-0">{picture}</div>}
        </div>
      </Container>

      <Specialists title="The method and the detail"
        intro={<>All methods of this step and their references are in the <a className="text-accent underline" href={repoFile("docs/methods/L6_decisions.md")}>L6 method document</a>.</>}>
        {more.map((p) => <DeepDive key={p.id} id={p.id} title={p.title} summary={p.summary} meta={p.meta}>{p.body}</DeepDive>)}
      </Specialists>

      <Container className="pt-16">
        <nav aria-label="Other questions" className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
          {prev ? <PagerCard to="back" href={`/decisions/${prev.key}/`} label={`D${prev.n}`} title={prev.question} /> : <span />}
          <PagerCard to="up" href="/decisions/" label="Overview" title="All eight questions" className="order-last col-span-2 sm:order-none sm:col-span-1" />
          {next ? <PagerCard to="on" href={`/decisions/${next.key}/`} label={`D${next.n}`} title={next.question} />
            : <PagerCard to="on" href="/methods/" label="Next" title="Methods and references" />}
        </nav>
      </Container>
    </>
  );
}
