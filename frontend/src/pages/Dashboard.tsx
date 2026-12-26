import { useQuery } from '@tanstack/react-query'
import { LightbulbIcon } from 'lucide-react'
import { Link } from 'react-router'
import { Notice, PageHeader, QueryState, Stat, StatStrip, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { useSettings, useWorkflows } from '@/hooks/queries'
import { api } from '@/services/api'
import type { Overview } from '@/types'
import { formatCost, formatNumber, humanize, timeAgo } from '@/utils/format'

export default function Dashboard() {
  const overview = useQuery({
    queryKey: ['overview'],
    queryFn: () => api.get<Overview>('/analytics'),
    refetchInterval: (q) => (q.state.data?.active_workflows ? 5000 : false),
  })
  const workflows = useWorkflows(20)
  const settings = useSettings()
  const data = overview.data
  const waiting = workflows.data?.items.filter((w) => w.status.startsWith('awaiting') || w.status === 'failed') ?? []
  const primary = settings.data?.providers.find((p) => p.slug === settings.data.config.primary_provider)

  return (
    <>
      <PageHeader
        title="Dashboard"
        actions={
          <Button asChild>
            <Link to="/topics">
              <LightbulbIcon /> Find topics
            </Link>
          </Button>
        }
      />
      {primary && !primary.configured && (
        <div className="mb-5">
          <Notice title={`No API key is set for ${primary.name}`}>
            AI steps cannot run until an administrator adds one in{' '}
            <Link to="/ai-settings" className="underline underline-offset-2">
              AI Settings
            </Link>
            .
          </Notice>
        </div>
      )}
      <QueryState query={overview}>
        {data && (
          <>
            <StatStrip>
              <Stat label="Topics" value={formatNumber(data.topics)} />
              <Stat label="Blogs" value={formatNumber(data.articles)} hint={`${data.approved_articles} approved`} />
              <Stat label="Waiting for you" value={formatNumber(data.pending_approvals)} hint={`${data.active_workflows} running now`} />
              <Stat label="Platform versions" value={formatNumber(data.platform_content)} />
              <Stat label="Published external posts" value={formatNumber(data.published_posts)} />
              <Stat label="Detected backlinks" value={formatNumber(data.detected_backlinks)} />
              <Stat
                label="AI requests, 30 days"
                value={formatNumber(data.usage.requests)}
                hint={`${data.usage.cache_hits} more answered from cache`}
              />
              <Stat label="Estimated cost, 30 days" value={formatCost(data.usage.estimated_cost_usd)} hint="At list price" />
            </StatStrip>

            <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
              <section className="min-w-0 border bg-card">
                <h2 className="border-b px-5 py-3.5 text-[15px]">Needs your attention</h2>
                {waiting.length ? (
                  <ul className="divide-y">
                    {waiting.map((workflow) => (
                      <li key={workflow.id}>
                        <Link
                          to={`/writer?workflow=${workflow.id}`}
                          className="flex items-center justify-between gap-3 px-5 py-3 text-sm hover:bg-muted/50"
                        >
                          <span className="min-w-0 truncate">{workflow.topic_title}</span>
                          <StatusBadge status={workflow.status} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="px-5 py-4 text-sm text-muted-foreground">Nothing is waiting for review.</p>
                )}
              </section>
              <section className="min-w-0 border bg-card">
                <h2 className="border-b px-5 py-3.5 text-[15px]">Recent activity</h2>
                {data.recent_activity.length ? (
                  <ul className="divide-y">
                    {data.recent_activity.map((entry) => (
                      <li key={entry.id} className="px-5 py-3 text-sm">
                        <div className="flex items-baseline justify-between gap-3">
                          <Link to={`/writer?workflow=${entry.workflow_id}`} className="min-w-0 truncate font-medium hover:underline">
                            {entry.topic}
                          </Link>
                          <time className="shrink-0 text-xs text-muted-foreground">{timeAgo(entry.created_at)}</time>
                        </div>
                        <p className="text-muted-foreground">
                          {humanize(entry.node)} {entry.status}
                          {entry.message && `: ${entry.message}`}
                        </p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="px-5 py-4 text-sm text-muted-foreground">No activity yet. Find a topic, then generate your first blog.</p>
                )}
              </section>
            </div>
          </>
        )}
      </QueryState>
    </>
  )
}
