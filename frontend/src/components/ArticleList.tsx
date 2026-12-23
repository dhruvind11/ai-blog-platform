import { ArrowLeftIcon, ChevronRightIcon, FileTextIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Choice, Empty, Pager, QueryState, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useArticle, useArticles } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import type { ArticleSummary } from '@/types'
import { timeAgo } from '@/utils/format'

const STATUSES = [
  { value: 'all', label: 'All statuses' },
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Pending approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
]

/**
 * Searchable, paged list of articles. By default a row opens the article on the
 * current page (`?article=<id>`) and the whole row is clickable.
 */
export function ArticleList({
  to = (article) => `?article=${article.id}`,
  action,
}: {
  to?: (article: ArticleSummary) => string
  action?: (article: ArticleSummary) => ReactNode
}) {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState(1)
  const articles = useArticles({ q, status: status === 'all' ? '' : status, page })
  const filtered = !!q || status !== 'all'
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        <Input
          type="search"
          aria-label="Search articles"
          placeholder="Search by title"
          className="w-64"
          value={q}
          onChange={(event) => {
            setQ(event.target.value)
            setPage(1)
          }}
        />
        <Choice
          label="Status"
          value={status}
          onChange={(value) => {
            setStatus(value)
            setPage(1)
          }}
          options={STATUSES}
        />
      </div>
      <QueryState query={articles}>
        {articles.data?.items.length ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Title</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Words</TableHead>
                  <TableHead>Updated</TableHead>
                  <TableHead>
                    <span className="sr-only">{action ? 'Actions' : 'Open'}</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {articles.data.items.map((article) => (
                  <TableRow key={article.id} className={cn(!action && 'relative focus-within:bg-muted/50')}>
                    <TableCell className="min-w-64 whitespace-normal">
                      <Link
                        to={to(article)}
                        // The overlay stretches the link over the row, so there is still one tab stop per article.
                        className={cn('font-medium hover:underline', !action && 'after:absolute after:inset-0')}
                      >
                        {article.title}
                      </Link>
                      <span className="block text-xs text-muted-foreground">{article.category}</span>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={article.status} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{article.word_count.toLocaleString()}</TableCell>
                    <TableCell className="text-muted-foreground">{timeAgo(article.updated_at)}</TableCell>
                    <TableCell className="text-right">
                      {action ? action(article) : <ChevronRightIcon className="ml-auto size-4 text-muted-foreground" aria-hidden />}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <Empty icon={FileTextIcon} title={filtered ? 'No matching articles' : 'No articles yet'}>
            {filtered ? 'Try another title or status.' : 'Articles appear here once the first draft is written.'}
          </Empty>
        )}
        {articles.data && <Pager {...articles.data} onPage={setPage} />}
      </QueryState>
    </>
  )
}

/** Names the open article on a studio page and links back to the list. */
export function ArticleBar({ id }: { id: string }) {
  const { data } = useArticle(id)
  return (
    <div className="mb-6 flex flex-wrap items-center gap-3 border-b pb-4">
      <Button asChild variant="outline" size="sm">
        <Link to="?">
          <ArrowLeftIcon aria-hidden /> All articles
        </Link>
      </Button>
      {data && (
        <>
          <p className="min-w-0 font-medium break-words">{data.title}</p>
          <StatusBadge status={data.status} />
        </>
      )}
    </div>
  )
}
