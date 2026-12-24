"use client";

import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { DemoBadge } from "@/components/demo-badge";
import { ErrorBanner } from "@/components/error-banner";
import { TimeseriesChart } from "@/components/charts";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { useApi } from "@/hooks/use-api";
import { API_V1 } from "@/lib/api";
import type { OverviewOut } from "@/lib/types";
import { money, ms, num, pct } from "@/lib/format";

export default function OverviewPage() {
  const { data, error, loading, refetch } = useApi<OverviewOut>(
    `${API_V1}/analytics/overview?days=30`,
  );

  const hasTraffic = Boolean(data && data.total_requests > 0);

  return (
    <div>
      <PageHeader
        title="Overview"
        description="Your AI safety gateway at a glance: requests checked, blocked, and estimated spend over the last 30 days."
        whenToUse="Start here to see whether your AI traffic is flowing normally and jump straight into testing a prompt or reviewing decisions."
        actions={
          <>
            {data?.demo_data_included ? <DemoBadge isDemo /> : null}
            <Link href="/playground">
              <Button size="sm">Try a prompt</Button>
            </Link>
          </>
        }
      />

      {loading ? (
        <div className="space-y-4">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : error ? (
        <ErrorBanner error={error} onRetry={refetch} />
      ) : !data ? (
        <EmptyState
          title="No data yet."
          description="Send a safe test prompt in the Playground to see how SentinelAI checks, masks, and logs a request."
          action={
            <Link href="/playground">
              <Button>Open Playground</Button>
            </Link>
          }
        />
      ) : (
        <div className="space-y-6">
          {!hasTraffic ? (
            <Card className="border-primary/30 bg-primary/5">
              <CardHeader>
                <CardTitle className="text-base">
                  New here? Run a 60-second walkthrough
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <p className="text-muted-foreground">
                  SentinelAI sits between your app and an AI model. Before a
                  prompt leaves your server, it checks for common secrets and
                  prompt-injection patterns, applies your safety rules, picks an
                  allowed model, and writes an audit record.
                </p>
                <ol className="grid gap-3 sm:grid-cols-3">
                  <li className="rounded-md border bg-background p-3">
                    <p className="font-medium">1. Test a prompt</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Try a safe example email or blocked attack string using the
                      built-in simulated model.
                    </p>
                    <Link
                      href="/playground"
                      className="mt-2 inline-block text-xs font-medium text-primary underline underline-offset-2"
                    >
                      Open Playground →
                    </Link>
                  </li>
                  <li className="rounded-md border bg-background p-3">
                    <p className="font-medium">2. Inspect the decision</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      See what rule fired, why a model was chosen, and whether
                      any text was masked.
                    </p>
                    <Link
                      href="/requests"
                      className="mt-2 inline-block text-xs font-medium text-primary underline underline-offset-2"
                    >
                      View Requests →
                    </Link>
                  </li>
                  <li className="rounded-md border bg-background p-3">
                    <p className="font-medium">3. Tune your rules</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Preview draft rules safely before turning them on for your
                      team.
                    </p>
                    <Link
                      href="/policies"
                      className="mt-2 inline-block text-xs font-medium text-primary underline underline-offset-2"
                    >
                      Review Policies →
                    </Link>
                  </li>
                </ol>
              </CardContent>
            </Card>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Total requests (30d)" value={num(data.total_requests)} />
            <StatCard label="Allowed & succeeded" value={num(data.successful_requests)} />
            <StatCard label="Blocked by policy" value={num(data.blocked_requests)} />
            <StatCard label="Errors" value={num(data.error_requests)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Avg latency" value={ms(data.avg_latency_ms)} />
            <StatCard
              label="Estimated spend"
              value={
                data.spend_pricing_available
                  ? money(data.estimated_spend_usd)
                  : "Unavailable"
              }
              note={
                data.spend_pricing_available
                  ? "Simulated mock models are $0.00"
                  : "Pricing not configured"
              }
            />
            <StatCard label="Pass rate" value={pct(data.policy_pass_rate)} />
            <StatCard label="Models used" value={num(data.unique_models)} />
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Requests per day</CardTitle>
            </CardHeader>
            <CardContent>
              <TimeseriesChart
                title="Requests per day"
                rows={data.series}
                series={[
                  { key: "total", label: "Total", value: (r) => r.total, format: (r) => num(r.total), color: "#64748b" },
                  { key: "success", label: "Success", value: (r) => r.success, format: (r) => num(r.success), color: "#10b981" },
                  { key: "blocked", label: "Blocked", value: (r) => r.blocked, format: (r) => num(r.blocked), color: "#f59e0b" },
                  { key: "error", label: "Error", value: (r) => r.error, format: (r) => num(r.error), color: "#ef4444" },
                ]}
              />
            </CardContent>
          </Card>

          <p className="text-xs text-muted-foreground">
            Privacy note: prompt text is not stored by default (
            <span className="font-mono">SENTINEL_STORE_PROMPT_CONTENT=false</span>
            ). Pattern-based checks reduce risk but cannot guarantee catching
            every secret or attack.
          </p>
        </div>
      )}
    </div>
  );
}

function StatCard({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note?: string;
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
        <p className="mt-1 text-2xl font-bold">{value}</p>
        {note ? <p className="mt-1 text-xs text-muted-foreground">{note}</p> : null}
      </CardContent>
    </Card>
  );
}
