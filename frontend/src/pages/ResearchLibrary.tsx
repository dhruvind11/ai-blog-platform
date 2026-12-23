import { useQuery } from '@tanstack/react-query'
import { ArrowLeftIcon, LibraryIcon, RefreshCwIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import {
  BusyButton,
  Empty,
  Field,
  Notice,
  PageHeader,
  Pager,
  QueryState,
  SafeLink,
  StatusBadge,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { useAction } from '@/hooks/queries'
import { api, query } from '@/services/api'
import type { Page, Research, ResearchSummary } from '@/types'
import { formatDate, formatDateTime, splitList, timeAgo } from '@/utils/format'

const isRunning = (status?: string) => status === 'pending' || status === 'running'

function Points({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <section>
      <h2 className="mb-2">{title}</h2>
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  )
}

function Detail({ id }: { id: string }) {
  const { canEdit } = useAuth()
  const navigate = useNavigate()
  const [urls, setUrls] = useState('')
  const research = useQuery({
    queryKey: ['research', id],
    queryFn: () => api.get<Research>(`/research/${id}`),
    refetchInterval: (q) => (isRunning(q.state.data?.status) ? 2500 : false),
  })
  const refresh = useAction(
    () => api.post<Research>(`/research/${id}/refresh`, { source_urls: splitList(urls) }),
    {
      invalidate: [['research-list']],
      onSuccess: (fresh) => {
        setUrls('')
        navigate(`/research/${fresh.id}`)
      },
    },
  )
  const data = research.data
  const expired = data?.expires_at && new Date(data.expires_at) < new Date()
  return (
    <>
      <Button asChild variant="ghost" size="sm" className="mb-3 -ml-2">
        <Link to="/research">
          <ArrowLeftIcon /> Research Library
        </Link>
      </Button>
      <QueryState query={research}>
        {data && (
          <div className="space-y-7">
            <PageHeader title={data.query} description={data.summary} actions={<StatusBadge status={data.status} />} />
            {isRunning(data.status) && (
              <p role="status" className="text-sm text-muted-foreground">
                Reading sources and checking facts. This page updates by itself.
              </p>
            )}
            {data.error && <Notice tone={data.status === 'failed' ? 'bad' : 'warn'}>{data.error}</Notice>}
            {data.retrieved_at && (
              <p className="text-sm text-muted-foreground">
                Retrieved {formatDateTime(data.retrieved_at)}.{' '}
                {data.expires_at && (expired ? 'Expired, so it will not be reused.' : `Reusable until ${formatDateTime(data.expires_at)}.`)}
              </p>
            )}
            {data.facts.length > 0 && (
              <section>
                <h2 className="mb-2">Verified facts</h2>
                <ul className="divide-y rounded-xl border">
                  {data.facts.map((fact, index) => (
                    <li key={index} className="space-y-1 p-4 text-sm">
                      <p>{fact.claim}</p>
                      <p className="text-muted-foreground">“{fact.quote}”</p>
                      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <SafeLink href={fact.source_url} />
                        {fact.time_sensitive && <StatusBadge status="needs_review" label="Time-sensitive" />}
                      </p>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <Points title="Unverified assumptions" items={data.assumptions} />
            <Points title="Conflicting information" items={data.conflicts} />
            <Points title="Possibly outdated" items={data.outdated} />
            {data.sources.length > 0 && (
              <section>
                <h2 className="mb-2">Sources</h2>
                <ul className="divide-y rounded-xl border">
                  {data.sources.map((source) => (
                    <li key={source.id} className="p-4 text-sm">
                      <SafeLink href={source.url} icon>
                        {source.title}
                      </SafeLink>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {source.publisher}. Published {formatDate(source.published_on)}. Retrieved {formatDateTime(source.retrieved_at)}.
                      </p>
                      <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <StatusBadge status={source.credibility} label={`${source.credibility} credibility`} />
                        {source.credibility_reason}
                      </p>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {canEdit && !isRunning(data.status) && (
              <section className="space-y-3 rounded-xl border p-5">
                <Field label="Refresh with extra sources (optional)" hint="One URL per line. Existing sources are fetched again.">
                  {(props) => <Textarea {...props} rows={3} value={urls} onChange={(event) => setUrls(event.target.value)} />}
                </Field>
                <BusyButton variant="outline" busy={refresh.isPending} onClick={() => refresh.mutate()}>
                  <RefreshCwIcon /> Refresh research
                </BusyButton>
              </section>
            )}
          </div>
        )}
      </QueryState>
    </>
  )
}

function List() {
  const { canEdit } = useAuth()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [topic, setTopic] = useState('')
  const [urls, setUrls] = useState('')
  const list = useQuery({
    queryKey: ['research-list', q, page],
    queryFn: () => api.get<Page<ResearchSummary>>(`/research${query({ q, page })}`),
    placeholderData: (previous) => previous,
    refetchInterval: (state) => (state.state.data?.items.some((r) => isRunning(r.status)) ? 3000 : false),
  })
  const start = useAction(
    () => api.post<Research>('/research', { query: topic, source_urls: splitList(urls) }),
    { invalidate: [['research-list']], onSuccess: (record) => navigate(`/research/${record.id}`) },
  )
  return (
    <>
      <PageHeader
        title="Research Library"
        description="Saved research is reused until it expires, which avoids paying for the same work twice."
      />
      {canEdit && (
        <form
          className="mb-8 space-y-4 rounded-xl border bg-card p-5"
          onSubmit={(event) => {
            event.preventDefault()
            start.mutate()
          }}
        >
          <Field label="Research a subject">
            {(props) => <Input {...props} required minLength={3} value={topic} onChange={(event) => setTopic(event.target.value)} />}
          </Field>
          <Field label="Source URLs (optional)" hint="One per line. Trusted sources you supply give the best results.">
            {(props) => <Textarea {...props} rows={2} value={urls} onChange={(event) => setUrls(event.target.value)} />}
          </Field>
          <BusyButton type="submit" busy={start.isPending}>
            Start research
          </BusyButton>
        </form>
      )}
      <Input
        aria-label="Search research"
        placeholder="Search research"
        className="mb-4 w-64"
        value={q}
        onChange={(event) => {
          setQ(event.target.value)
          setPage(1)
        }}
      />
      <QueryState query={list}>
        {list.data?.items.length ? (
          <ul className="divide-y rounded-xl border">
            {list.data.items.map((item) => (
              <li key={item.id}>
                <Link to={`/research/${item.id}`} className="flex items-start justify-between gap-4 p-4 text-sm hover:bg-muted/50">
                  <span className="min-w-0">
                    <span className="font-medium">{item.query}</span>
                    <span className="mt-0.5 line-clamp-2 block text-muted-foreground">{item.summary || item.error}</span>
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1">
                    <StatusBadge status={item.status} />
                    <time className="text-xs text-muted-foreground">{timeAgo(item.created_at)}</time>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <Empty icon={LibraryIcon} title="No research found">
            Research is saved here when you generate a blog or start it above.
          </Empty>
        )}
        {list.data && <Pager {...list.data} onPage={setPage} />}
      </QueryState>
    </>
  )
}

export default function ResearchLibrary() {
  const { id } = useParams()
  return id ? <Detail key={id} id={id} /> : <List />
}
