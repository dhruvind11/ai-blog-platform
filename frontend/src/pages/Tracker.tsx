import { useQuery } from '@tanstack/react-query'
import { SendIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Choice, Empty, PageHeader, Pager, QueryState, SafeLink, StatusBadge } from '@/components/common'
import { PublicationForm } from '@/components/PublicationForm'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAuth } from '@/context/auth'
import { api, query } from '@/services/api'
import type { Page, PlatformContent } from '@/types'
import { formatDate } from '@/utils/format'

export default function Tracker() {
  const { canEdit } = useAuth()
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<PlatformContent | null>(null)
  const items = useQuery({
    queryKey: ['tracker', status, page],
    queryFn: () => api.get<Page<PlatformContent>>(`/platform-content${query({ status: status === 'all' ? '' : status, page })}`),
    placeholderData: (previous) => previous,
  })
  return (
    <>
      <PageHeader
        title="Publishing Tracker"
        description="Record what you published and where. Recording a URL also updates the approved backlinks on that page."
        actions={
          <Choice
            label="Status"
            value={status}
            onChange={(value) => {
              setStatus(value)
              setPage(1)
            }}
            options={[
              { value: 'all', label: 'All statuses' },
              { value: 'not_ready', label: 'Needs approval' },
              { value: 'ready_to_publish', label: 'Ready to publish' },
              { value: 'published', label: 'Published' },
              { value: 'rejected', label: 'Rejected' },
              { value: 'skipped', label: 'Skipped' },
            ]}
          />
        }
      />
      <QueryState query={items}>
        {items.data?.items.length ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Content</TableHead>
                  <TableHead>Platform</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Published</TableHead>
                  <TableHead>
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.data.items.map((item) => (
                  <TableRow key={item.id}>
                    <TableCell className="min-w-64 whitespace-normal">
                      <Link className="font-medium hover:underline" to={`/platforms?article=${item.article_id}&platform=${item.platform.slug}`}>
                        {item.title || item.article_title}
                      </Link>
                      {item.notes && <span className="block text-xs text-muted-foreground">{item.notes}</span>}
                    </TableCell>
                    <TableCell>{item.platform.name}</TableCell>
                    <TableCell>
                      <StatusBadge status={item.publication_status} label={item.publication_status === 'not_ready' ? 'Needs approval' : undefined} />
                    </TableCell>
                    <TableCell className="max-w-56 whitespace-normal">
                      {item.published_url ? (
                        <>
                          <SafeLink href={item.published_url} />
                          <span className="block text-xs text-muted-foreground">{formatDate(item.published_at)}</span>
                        </>
                      ) : (
                        <span className="text-muted-foreground">Not published</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right whitespace-nowrap">
                      {canEdit && (
                        <Button size="sm" variant="outline" onClick={() => setEditing(item)}>
                          Update
                        </Button>
                      )}
                      {item.publication_status === 'published' && !item.platform.is_primary && (
                        <Button asChild size="sm" variant="ghost">
                          <Link to={`/backlinks?article=${item.article_id}`}>Verify links</Link>
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <Empty icon={SendIcon} title="Nothing to publish yet">
            Platform content appears here once it is generated.
          </Empty>
        )}
        {items.data && <Pager {...items.data} onPage={setPage} />}
      </QueryState>
      <Dialog open={!!editing} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>{editing?.platform.name}</DialogTitle>
            <DialogDescription>{editing?.title || editing?.article_title}</DialogDescription>
          </DialogHeader>
          {editing && <PublicationForm key={editing.id} content={editing} onDone={() => setEditing(null)} />}
        </DialogContent>
      </Dialog>
    </>
  )
}
