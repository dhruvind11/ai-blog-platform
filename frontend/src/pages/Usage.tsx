import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Choice, Notice, PageHeader, QueryState, Stat, StatStrip, StatusBadge } from '@/components/common'
import { DailyColumns } from '@/components/charts'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Progress } from '@/components/ui/progress'
import { api } from '@/services/api'
import type { UsageReport } from '@/types'
import { formatCost, formatNumber, humanize, timeAgo } from '@/utils/format'

function Limit({ label, used, limit }: { label: string; used: number; limit: number }) {
  return (
    <div className="space-y-2 rounded-xl border p-4 text-sm">
      <div className="flex justify-between gap-3">
        <span>{label}</span>
        <span className="tabular-nums">
          {used.toLocaleString()} {limit ? `of ${limit.toLocaleString()}` : '(no limit)'}
        </span>
      </div>
      {limit > 0 && <Progress value={Math.min(100, (100 * used) / limit)} aria-label={label} />}
    </div>
  )
}

interface GroupRow {
  name: string
  requests: number
  input_tokens: number | null
  output_tokens: number | null
  estimated_cost_usd: number | string | null
}

function GroupTable({ title, rows }: { title: string; rows: GroupRow[] }) {
  return (
    <section className="min-w-0">
      <h2 className="mb-2">{title}</h2>
      <div className="rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead className="text-right">Requests</TableHead>
              <TableHead className="text-right">Input tokens</TableHead>
              <TableHead className="text-right">Output tokens</TableHead>
              <TableHead className="text-right">Estimate</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.name}>
                <TableCell>{row.name}</TableCell>
                <TableCell className="text-right tabular-nums">{row.requests}</TableCell>
                <TableCell className="text-right tabular-nums">{formatNumber(row.input_tokens)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatNumber(row.output_tokens)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatCost(row.estimated_cost_usd)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}

export default function Usage() {
  const [days, setDays] = useState('30')
  const usage = useQuery({
    queryKey: ['usage', days],
    queryFn: () => api.get<UsageReport>(`/analytics/llm-usage?days=${days}`),
    placeholderData: (previous) => previous,
  })
  const data = usage.data
  return (
    <>
      <PageHeader
        title="AI Usage & Costs"
        description={data?.cost_note}
        actions={
          <Choice
            label="Period"
            value={days}
            onChange={setDays}
            options={[
              { value: '7', label: 'Last 7 days' },
              { value: '30', label: 'Last 30 days' },
              { value: '90', label: 'Last 90 days' },
            ]}
          />
        }
      />
      <QueryState query={usage}>
        {data && (
          <div className="space-y-7">
            <StatStrip>
              <Stat label="API requests" value={formatNumber(data.totals.requests)} hint={`${data.totals.failed} failed or retried`} />
              <Stat label="Answered from cache" value={formatNumber(data.totals.cache_hits)} hint="Used no tokens" />
              <Stat
                label="Tokens"
                value={
                  data.totals.input_tokens === null ? 'None yet' : formatNumber(data.totals.input_tokens + (data.totals.output_tokens ?? 0))
                }
                hint={
                  data.totals.input_tokens === null
                    ? undefined
                    : `${formatNumber(data.totals.input_tokens)} in, ${formatNumber(data.totals.output_tokens)} out`
                }
              />
              <Stat
                label="Estimated cost"
                value={formatCost(data.totals.estimated_cost_usd)}
                hint={
                  data.totals.avg_latency_ms === null
                    ? 'At list price'
                    : `At list price. Average response ${(Number(data.totals.avg_latency_ms) / 1000).toFixed(1)}s`
                }
              />
            </StatStrip>
            {(data.totals.tokens_unreported > 0 || data.totals.cost_unreported > 0) && (
              <Notice tone="info">
                {data.totals.tokens_unreported} calls reported no token counts and {data.totals.cost_unreported} have no known price. They
                are left out of the totals.
              </Notice>
            )}
            <section>
              <h2 className="mb-2">Today's limits (UTC)</h2>
              <div className="grid gap-3 sm:grid-cols-2">
                <Limit label="Requests" used={data.today.requests} limit={data.limits.requests} />
                <Limit
                  label="Tokens"
                  used={(data.today.input_tokens ?? 0) + (data.today.output_tokens ?? 0)}
                  limit={data.limits.tokens}
                />
              </div>
            </section>
            <section className="rounded-xl border p-5">
              <h2 className="mb-4">Tokens per day</h2>
              <DailyColumns
                unit="tokens"
                empty="No AI usage in this period."
                rows={data.by_day.map((row) => ({ date: row.date, value: (row.input_tokens ?? 0) + (row.output_tokens ?? 0) }))}
              />
            </section>
            <div className="grid gap-7 xl:grid-cols-2">
              <GroupTable title="By agent" rows={data.by_agent.map((row) => ({ ...row, name: humanize(row.agent) }))} />
              <GroupTable title="By model" rows={data.by_model.map((row) => ({ ...row, name: row.model }))} />
            </div>
            <section>
              <h2 className="mb-2">Recent requests</h2>
              <div className="rounded-xl border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>When</TableHead>
                      <TableHead>Agent</TableHead>
                      <TableHead>Model</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">In / out</TableHead>
                      <TableHead className="text-right">Time</TableHead>
                      <TableHead className="text-right">Retry</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.recent.map((row) => (
                      <TableRow key={row.id}>
                        <TableCell className="text-muted-foreground">{timeAgo(row.created_at)}</TableCell>
                        <TableCell>{humanize(row.agent)}</TableCell>
                        <TableCell>{row.model}</TableCell>
                        <TableCell className="max-w-72 whitespace-normal">
                          <StatusBadge status={row.status} />
                          {row.error && <span className="mt-1 block text-xs break-words text-muted-foreground">{row.error}</span>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {row.status === 'cache_hit' ? 'None' : `${formatNumber(row.input_tokens)} / ${formatNumber(row.output_tokens)}`}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{(row.latency_ms / 1000).toFixed(1)}s</TableCell>
                        <TableCell className="text-right tabular-nums">{row.retry_count}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </section>
          </div>
        )}
      </QueryState>
    </>
  )
}
