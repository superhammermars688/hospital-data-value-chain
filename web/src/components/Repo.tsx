import Link from "next/link";
import type { ReactNode } from "react";
import { CODE_PUBLIC, repoFile } from "@/lib/site";

const LOOK = "text-accent underline";

/** A file of the repository: a link while the code is public, otherwise the same words without one. */
export function RepoLink({ file, className = LOOK, children }: { file: string; className?: string; children: ReactNode }) {
  return CODE_PUBLIC ? <a className={className} href={repoFile(file)}>{children}</a> : <>{children}</>;
}

/** Where a method is written out: the document of the layer, or, while the code is not public, its part of the methods page. */
export function MethodDocument({ layer, file }: { layer: string; file: string }) {
  return CODE_PUBLIC
    ? <a className={LOOK} href={repoFile(`docs/methods/${file}`)}>{layer} method document</a>
    : <Link className={LOOK} href={`/methods/#${layer.toLowerCase()}`}>{layer} part of the methods page</Link>;
}
