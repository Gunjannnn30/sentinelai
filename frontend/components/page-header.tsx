import Link from "next/link";

export function PageHeader({
  title,
  description,
  whenToUse,
  backHref,
  backLabel,
  actions,
}: {
  title: string;
  description?: string;
  whenToUse?: string;
  backHref?: string;
  backLabel?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 space-y-2">
      {backHref ? (
        <Link
          href={backHref}
          className="inline-flex items-center text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          ← {backLabel ?? "Back to Overview"}
        </Link>
      ) : null}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="max-w-3xl">
          <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
          {description ? (
            <p className="mt-1 text-sm text-muted-foreground">{description}</p>
          ) : null}
          {whenToUse ? (
            <p className="mt-1.5 text-xs text-muted-foreground">
              <span className="font-medium text-foreground">When to use this:</span>{" "}
              {whenToUse}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
    </div>
  );
}
