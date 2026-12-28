"use client";

// First paint shows this shell with real words while the session check runs,
// instead of a blank skeleton for as long as the API takes to wake.
// Sidebar + top bar shell. Core views help app teams put a safety layer in
// front of an LLM and understand decisions; engineering internals live in a
// clearly labelled Advanced section.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/hooks/use-auth";
import { SystemStatus } from "@/components/system-status";
import { ThemeToggle } from "@/components/theme-toggle";
import { canAdmin, canWrite } from "@/lib/role";

interface NavItem {
  href: string;
  label: string;
  hint: string;
  /** Minimum role required to see the entry. */
  min?: "developer" | "admin";
}

const CORE_NAV: NavItem[] = [
  { href: "/", label: "Overview", hint: "Summary" },
  { href: "/playground", label: "Playground", hint: "Test a prompt" },
  { href: "/requests", label: "Requests", hint: "Decision log" },
  { href: "/policies", label: "Policies", hint: "Safety rules", min: "developer" },
  { href: "/analytics", label: "Analytics", hint: "Spend & alerts" },
];

const ADVANCED_NAV: NavItem[] = [
  { href: "/providers", label: "Providers", hint: "API connections", min: "developer" },
  { href: "/models", label: "Models", hint: "Routing allowlist", min: "developer" },
  { href: "/evaluations", label: "Evaluations", hint: "Regression checks" },
  { href: "/audit", label: "Audit", hint: "Verify & export", min: "developer" },
  { href: "/settings", label: "Settings", hint: "Org & roles", min: "admin" },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

function allowItem(item: NavItem, role: string | undefined): boolean {
  if (!item.min) return true;
  return item.min === "admin" ? canAdmin(role as never) : canWrite(role as never);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { me, loading, logout } = useAuth();
  const [advancedOpenMobile, setAdvancedOpenMobile] = useState(false);

  useEffect(() => {
    if (!loading && !me) router.replace("/login");
  }, [loading, me, router]);

  if (loading) {
    // First paint carries the page's own words: the brand, the sections, and
    // what the product does. A blank skeleton told a first-time visitor
    // nothing for as long as the session check took.
    return (
      <div className="flex min-h-screen flex-col md:flex-row">
        <aside className="w-full shrink-0 border-b bg-card md:min-h-screen md:w-60 md:border-b-0 md:border-r">
          <div className="flex items-center justify-between p-4">
            <div className="leading-tight">
              <span className="block text-lg font-bold tracking-tight">
                Sentinel<span className="text-primary">AI</span>
              </span>
              <span className="block text-[11px] text-muted-foreground">
                AI safety gateway
              </span>
            </div>
          </div>
          <nav aria-label="Primary navigation" className="flex flex-col gap-3 p-2">
            <div className="flex gap-1 overflow-x-auto pb-1 md:flex-col md:overflow-visible md:pb-0">
              {CORE_NAV.map((item) => (
                <span
                  key={item.href}
                  className="shrink-0 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground"
                >
                  <span className="block">{item.label}</span>
                  <span className="hidden text-[11px] font-normal text-muted-foreground/80 md:block">
                    {item.hint}
                  </span>
                </span>
              ))}
            </div>
          </nav>
        </aside>
        <main className="flex-1 p-6 md:p-8">
          <h1 className="text-2xl font-semibold tracking-tight">
            Checking your session
          </h1>
          <p className="mt-3 max-w-prose text-sm text-muted-foreground">
            SentinelAI sits between your app and an AI model. Before a prompt
            leaves your server it checks for secrets and prompt-injection
            patterns, applies your safety rules, picks an allowed model, and
            writes an audit record.
          </p>
          <p className="mt-4 text-xs text-muted-foreground">
            The first load can take a few seconds while the API wakes up.
          </p>
        </main>
      </div>
    );
  }

  if (!me) return null;

  const coreItems = CORE_NAV.filter((item) => allowItem(item, me.role));
  const advancedItems = ADVANCED_NAV.filter((item) => allowItem(item, me.role));
  const inAdvanced = advancedItems.some((item) => isActive(pathname, item.href));

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="w-full shrink-0 border-b bg-card md:min-h-screen md:w-60 md:border-b-0 md:border-r">
        <div className="flex items-center justify-between p-4">
          <Link href="/" className="leading-tight">
            <span className="block text-lg font-bold tracking-tight">
              Sentinel<span className="text-primary">AI</span>
            </span>
            <span className="block text-[11px] text-muted-foreground">
              AI safety gateway
            </span>
          </Link>
          <div className="md:hidden">
            <SystemStatus />
          </div>
        </div>

        <nav aria-label="Primary navigation" className="flex flex-col gap-3 p-2">
          <div className="flex gap-1 overflow-x-auto pb-1 md:flex-col md:overflow-visible md:pb-0">
            {coreItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={isActive(pathname, item.href) ? "page" : undefined}
                className={`shrink-0 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  isActive(pathname, item.href)
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
                }`}
              >
                <span className="block">{item.label}</span>
                <span
                  className={`hidden text-[11px] font-normal md:block ${
                    isActive(pathname, item.href)
                      ? "text-primary-foreground/80"
                      : "text-muted-foreground/80"
                  }`}
                >
                  {item.hint}
                </span>
              </Link>
            ))}
          </div>

          {advancedItems.length > 0 ? (
            <div className="border-t pt-2">
              <button
                type="button"
                aria-expanded={advancedOpenMobile || inAdvanced}
                onClick={() => setAdvancedOpenMobile((open) => !open)}
                className="flex w-full items-center justify-between px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground md:pointer-events-none"
              >
                <span>Advanced (Engineering)</span>
                <span aria-hidden="true" className="text-[10px] md:hidden">
                  {advancedOpenMobile || inAdvanced ? "▴" : "▾"}
                </span>
              </button>
              <div
                className={`mt-1 gap-1 overflow-x-auto md:flex md:flex-col md:overflow-visible ${
                  advancedOpenMobile || inAdvanced ? "flex" : "hidden"
                }`}
              >
                {advancedItems.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={isActive(pathname, item.href) ? "page" : undefined}
                    className={`shrink-0 rounded-md px-3 py-1.5 text-sm transition-colors ${
                      isActive(pathname, item.href)
                        ? "bg-primary font-medium text-primary-foreground"
                        : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
                    }`}
                  >
                    <span className="block">{item.label}</span>
                    <span
                      className={`hidden text-[11px] font-normal md:block ${
                        isActive(pathname, item.href)
                          ? "text-primary-foreground/80"
                          : "text-muted-foreground/80"
                      }`}
                    >
                      {item.hint}
                    </span>
                  </Link>
                ))}
              </div>
            </div>
          ) : null}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b bg-card px-4 py-3 md:px-8">
          <div className="flex flex-wrap items-center gap-3">
            <span className="rounded-full bg-muted px-3 py-1 text-sm font-medium">
              {me.org.name}
            </span>
            <span className="hidden text-xs uppercase tracking-wide text-muted-foreground sm:inline">
              {me.role}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="hidden md:inline">
              <SystemStatus />
            </span>
            <ThemeToggle />
            <details className="relative">
              <summary className="inline-flex cursor-pointer list-none items-center gap-2 rounded-md border border-input px-3 py-1.5 text-sm hover:bg-accent">
                {me.user.full_name || me.user.email}
              </summary>
              <div className="absolute right-0 z-40 mt-1 w-48 rounded-md border bg-background p-1 shadow-lg">
                <div className="px-3 py-2 text-xs text-muted-foreground">
                  {me.user.email}
                </div>
                <button
                  type="button"
                  onClick={() => void logout()}
                  className="w-full rounded-sm px-3 py-2 text-left text-sm hover:bg-accent"
                >
                  Sign out
                </button>
              </div>
            </details>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-8">{children}</main>
      </div>
    </div>
  );
}
