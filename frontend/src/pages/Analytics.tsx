import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { PageHeader, QueryState, Stat, StatStrip } from '@/components/common'
import { BarList, DailyColumns } from '@/components/charts'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/services/api'
import type { BacklinkAnalytics, PlatformAnalytics } from '@/types'
import { humanize } from '@/utils/format'

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-xl border p-5">
      <h2 className="mb-4">{title}</h2>
      {children}
    </section>
  )
}

export default function Analytics() {
  const links = useQuery({ queryKey: ['analytics', 'backlinks'], queryFn: () => api.get<BacklinkAnalytics>('/analytics/backlinks') })
  const platforms = useQuery({ queryKey: ['analytics', 'platforms'], queryFn: () => api.get<PlatformAnalytics[]>('/analytics/platforms') })
  const data = links.data
  return (
    <>
      <PageHeader title="Analytics" description={data?.note} />
      <QueryState query={links}>
        {data && (
          <div className="space-y-6">
            <StatStrip>
              <Stat label="Published external posts" value={data.published_posts} />
              <Stat label="Backlink records" value={data.total} />
              <Stat label="Detected links" value={data.detected} />
              <Stat label="Missing links" value={data.missing} />
              <Stat label="Removed links" value={data.removed} />
            </StatStrip>
            <Panel title="External posts published per day">
              <DailyColumns
                unit="posts"
                rows={data.timeline.map((row) => ({ date: row.date, value: row.count }))}
                empty="No external posts recorded yet."
              />
            </Panel>
            <div className="grid gap-6 md:grid-cols-3">
              <Panel title="Backlinks by platform">
                <BarList rows={data.by_platform.map((row) => ({ label: row.name, value: row.count }))} empty="No backlinks yet." />
              </Panel>
              <Panel title="Backlinks by target page">
                <BarList rows={data.by_target.map((row) => ({ label: row.url, value: row.count }))} empty="No target pages yet." />
              </Panel>
              <Panel title="Detected links by attribute">
                <BarList
                  rows={Object.entries(data.by_attribute).map(([label, value]) => ({ label: humanize(label), value }))}
                  empty="No links detected yet."
                />
              </Panel>
            </div>
          </div>
        )}
      </QueryState>
      <div className="mt-6">
        <QueryState query={platforms}>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Platform</TableHead>
                  {['Generated', 'Ready', 'Published', 'Skipped', 'Rejected'].map((heading) => (
                    <TableHead key={heading} className="text-right">
                      {heading}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {platforms.data?.map((row) => (
                  <TableRow key={row.name}>
                    <TableCell>
                      {row.name}
                      {!row.is_enabled && <span className="text-muted-foreground"> (disabled)</span>}
                    </TableCell>
                    {[row.generated, row.ready, row.published, row.skipped, row.rejected].map((value, index) => (
                      <TableCell key={index} className="text-right tabular-nums">
                        {value}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </QueryState>
      </div>
    </>
  )
}
