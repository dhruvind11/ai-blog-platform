import { useQuery } from '@tanstack/react-query'
import { LinkIcon, SparklesIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import {
  BusyButton,
  Choice,
  CopyButton,
  Empty,
  Field,
  Notice,
  PageHeader,
  Pager,
  QueryState,
  SafeLink,
  Stat, StatStrip,
  StatusBadge,
} from '@/components/common'
import { BarList } from '@/components/charts'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { useAction, useArticles, usePlatforms } from '@/hooks/queries'
import { api, query } from '@/services/api'
import type { Backlink, BacklinkAnalytics, BacklinkDetail, Page } from '@/types'
import { formatDateTime, humanize } from '@/utils/format'

const LIVE = ['published', 'link_detected', 'link_not_found', 'removed']
const STATUSES = [
  'suggested', 'approved', 'ready_to_publish', 'published', 'link_detected', 'link_not_found', 'removed',
  'platform_rejected', 'skipped',
]
const ATTRIBUTES: Record<string, string> = {
  ordinary: 'No restriction (dofollow/ordinary)',
  nofollow: 'nofollow',
  ugc: 'ugc',
  sponsored: 'sponsored',
  unknown: 'Unknown',
}
const INVALIDATE = [['backlinks'], ['backlink'], ['analytics'], ['overview']]

function Step({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3 border-t pt-4">
      <h3>{title}</h3>
      {children}
    </section>
  )
}

function DetailForm({ link }: { link: BacklinkDetail }) {
  const { canEdit } = useAuth()
  const [anchor, setAnchor] = useState(link.anchor_text)
  const [destination, setDestination] = useState(link.destination_url ?? '')
  const [notes, setNotes] = useState(link.notes)
  const [published, setPublished] = useState(link.publication_url ?? '')
  const [manual, setManual] = useState(false)
  const [attribute, setAttribute] = useState('unknown')
  const [seenAnchor, setSeenAnchor] = useState('')
  const live = LIVE.includes(link.status)
  const url = `/backlinks/${link.id}`

  const save = useAction(
    (status?: string) =>
      api.put(url, { anchor_text: anchor, notes, ...(destination && { destination_url: destination }), ...(status && { status }) }),
    { invalidate: INVALIDATE, success: 'Backlink saved' },
  )
  const record = useAction(
    () => api.post(`${url}/record-publication`, { publication_url: published, ...(destination && { destination_url: destination }) }),
    { invalidate: INVALIDATE, success: 'Publication recorded' },
  )
  const verify = useAction(
    (result: 'detected' | 'not_found' | null) =>
      api.post<BacklinkDetail>(`${url}/verify`, { manual_result: result, link_attribute: attribute, anchor_text: seenAnchor }),
    { invalidate: INVALIDATE, onSuccess: (updated) => setManual(updated.verifications[0]?.result === 'inaccessible') },
  )
  const latest = link.verifications[0]
  return (
    <div className="space-y-5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={link.status} />
        {link.status === 'link_detected' && <span className="text-muted-foreground">{ATTRIBUTES[link.link_attribute]}</span>}
      </div>
      {link.risk_flags.length > 0 && (
        <Notice title="Possible spam risks">
          <ul className="list-disc pl-5">
            {link.risk_flags.map((flag) => (
              <li key={flag}>{flag}</li>
            ))}
          </ul>
        </Notice>
      )}
      <dl className="space-y-2">
        {[
          ['Why', link.purpose],
          ['Where', link.placement],
          ['Context', link.link_context],
        ].map(
          ([term, value]) =>
            value && (
              <div key={term} className="grid grid-cols-[5rem_1fr] gap-2">
                <dt className="text-muted-foreground">{term}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
      </dl>
      <fieldset disabled={!canEdit} className="space-y-4">
        <Field label="Anchor text">
          {(props) => <Input {...props} value={anchor} onChange={(event) => setAnchor(event.target.value)} />}
        </Field>
        <Field
          label="Destination URL"
          hint={link.destination_url ? undefined : 'Filled in automatically when you record your website publication.'}
        >
          {(props) => (
            <Input {...props} type="url" placeholder="https://" value={destination} onChange={(event) => setDestination(event.target.value)} />
          )}
        </Field>
        <Field label="Notes">
          {(props) => <Textarea {...props} rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} />}
        </Field>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <BusyButton variant="outline" busy={save.isPending} onClick={() => save.mutate(undefined)}>
              Save
            </BusyButton>
            {!live && link.status !== 'approved' && link.status !== 'ready_to_publish' && (
              <Button type="button" disabled={save.isPending} onClick={() => save.mutate('approved')}>
                Approve
              </Button>
            )}
            {!live && link.status !== 'skipped' && (
              <Button type="button" variant="ghost" disabled={save.isPending} onClick={() => save.mutate('skipped')}>
                Skip
              </Button>
            )}
            <CopyButton text={anchor} label="Copy anchor" size="default" />
            <CopyButton text={destination} label="Copy URL" size="default" />
          </div>
        )}
      </fieldset>

      {canEdit && (
        <Step title="Published page">
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              record.mutate()
            }}
          >
            <Field label="URL of the external post" className="min-w-60 flex-1">
              {(props) => (
                <Input {...props} type="url" required placeholder="https://" value={published} onChange={(event) => setPublished(event.target.value)} />
              )}
            </Field>
            <BusyButton type="submit" variant="outline" busy={record.isPending}>
              {live ? 'Update' : 'Record'}
            </BusyButton>
          </form>
        </Step>
      )}

      {live && (
        <Step title="Verification">
          {canEdit && (
            <div className="flex flex-wrap gap-2">
              <BusyButton busy={verify.isPending} onClick={() => verify.mutate(null)}>
                Check the page
              </BusyButton>
              <Button variant="ghost" onClick={() => setManual(!manual)}>
                Enter result manually
              </Button>
            </div>
          )}
          {latest && (
            <p>
              Last checked {formatDateTime(link.last_checked_at)}. {latest.detail}
            </p>
          )}
          {manual && canEdit && (
            <div className="space-y-3 rounded-lg border p-3">
              <p className="text-muted-foreground">Open the page yourself and record what you see.</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Link attribute">
                  {(props) => (
                    <Choice
                      id={props.id}
                      value={attribute}
                      onChange={setAttribute}
                      options={Object.entries(ATTRIBUTES).map(([value, label]) => ({ value, label }))}
                    />
                  )}
                </Field>
                <Field label="Anchor text on the page">
                  {(props) => <Input {...props} value={seenAnchor} onChange={(event) => setSeenAnchor(event.target.value)} />}
                </Field>
              </div>
              <div className="flex gap-2">
                <Button size="sm" disabled={verify.isPending} onClick={() => verify.mutate('detected')}>
                  Link is there
                </Button>
                <Button size="sm" variant="outline" disabled={verify.isPending} onClick={() => verify.mutate('not_found')}>
                  Link is missing
                </Button>
              </div>
            </div>
          )}
          {link.verifications.length > 0 && (
            <ul className="divide-y rounded-lg border" aria-label="Verification history">
              {link.verifications.map((entry) => (
                <li key={entry.id} className="space-y-1 p-3">
                  <p className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={entry.result} />
                    <span className="text-muted-foreground">
                      {formatDateTime(entry.created_at)}, {entry.method}
                      {entry.http_status && `, HTTP ${entry.http_status}`}
                    </span>
                  </p>
                  <p>
                    {entry.detail}
                    {entry.anchor_text && ` Anchor: “${entry.anchor_text}”.`}
                    {entry.raw_rel && ` rel="${entry.raw_rel}".`}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Step>
      )}
    </div>
  )
}

function Detail({ id, onClose }: { id: string | null; onClose: () => void }) {
  const link = useQuery({
    queryKey: ['backlink', id],
    queryFn: () => api.get<BacklinkDetail>(`/backlinks/${id}`),
    enabled: !!id,
  })
  return (
    <Dialog open={!!id} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{link.data?.platform_name ?? 'Backlink'}</DialogTitle>
          <DialogDescription>{link.data?.article_title}</DialogDescription>
        </DialogHeader>
        <QueryState query={link}>{link.data && <DetailForm key={link.data.id + link.data.status} link={link.data} />}</QueryState>
      </DialogContent>
    </Dialog>
  )
}

export default function Backlinks() {
  const { canEdit } = useAuth()
  const [params, setParams] = useSearchParams()
  const article = params.get('article') ?? ''
  const [status, setStatus] = useState('all')
  const [platform, setPlatform] = useState('all')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<string | null>(null)
  const platforms = usePlatforms()
  const articles = useArticles({ size: 100 })
  const stats = useQuery({ queryKey: ['analytics', 'backlinks'], queryFn: () => api.get<BacklinkAnalytics>('/analytics/backlinks') })
  const links = useQuery({
    queryKey: ['backlinks', article, status, platform, page],
    queryFn: () =>
      api.get<Page<Backlink>>(
        `/backlinks${query({
          article_id: article,
          status: status === 'all' ? '' : status,
          platform_id: platform === 'all' ? '' : platform,
          page,
        })}`,
      ),
    placeholderData: (previous) => previous,
  })
  const suggest = useAction(() => api.post<Backlink[]>('/backlinks/suggest', { article_id: article }), { invalidate: INVALIDATE })
  const filter = (apply: (value: string) => void) => (value: string) => {
    apply(value)
    setPage(1)
  }

  return (
    <>
      <PageHeader
        title="Backlink Manager"
        description="Plan relevant links, record where they were published and check that they are still there."
        actions={
          canEdit &&
          article && (
            <BusyButton busy={suggest.isPending} onClick={() => suggest.mutate()}>
              <SparklesIcon /> Suggest links
            </BusyButton>
          )
        }
      />
      {suggest.isSuccess && !suggest.data.length && (
        <div className="mb-4">
          <Notice tone="info">No natural link opportunities were found. Generate platform content first if there is none.</Notice>
        </div>
      )}
      {stats.data && (
        <>
          <StatStrip>
            <Stat label="Backlink records" value={stats.data.total} />
            <Stat label="Detected" value={stats.data.detected} />
            <Stat label="Missing" value={stats.data.missing} />
            <Stat label="Removed" value={stats.data.removed} />
          </StatStrip>
          {stats.data.total > 0 && (
            <details className="mt-3 rounded-xl border p-4">
              <summary className="cursor-pointer text-sm font-medium">Platform and target page distribution</summary>
              <div className="mt-4 grid gap-8 sm:grid-cols-2">
                <BarList rows={stats.data.by_platform.map((r) => ({ label: r.name, value: r.count }))} empty="No records." />
                <BarList rows={stats.data.by_target.map((r) => ({ label: r.url, value: r.count }))} empty="No target pages yet." />
              </div>
            </details>
          )}
        </>
      )}
      <div className="mt-6 mb-4 flex flex-wrap gap-2">
        <Choice
          label="Article"
          className="w-72"
          value={article || 'all'}
          onChange={filter((value) => setParams(value === 'all' ? {} : { article: value }))}
          options={[{ value: 'all', label: 'All articles' }, ...(articles.data?.items ?? []).map((a) => ({ value: a.id, label: a.title }))]}
        />
        <Choice
          label="Platform"
          value={platform}
          onChange={filter(setPlatform)}
          options={[
            { value: 'all', label: 'All platforms' },
            ...(platforms.data ?? []).filter((p) => !p.is_primary).map((p) => ({ value: p.id, label: p.name })),
          ]}
        />
        <Choice
          label="Status"
          value={status}
          onChange={filter(setStatus)}
          options={[{ value: 'all', label: 'All statuses' }, ...STATUSES.map((value) => ({ value, label: humanize(value) }))]}
        />
      </div>
      <QueryState query={links}>
        {links.data?.items.length ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Anchor and destination</TableHead>
                  <TableHead>Platform</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Attribute</TableHead>
                  <TableHead>
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {links.data.items.map((link) => (
                  <TableRow key={link.id}>
                    <TableCell className="min-w-64 whitespace-normal">
                      <span className="font-medium">{link.anchor_text}</span>
                      <span className="block text-xs text-muted-foreground">
                        {link.destination_url ? <SafeLink href={link.destination_url} /> : 'Waiting for the article to go live'}
                      </span>
                    </TableCell>
                    <TableCell>{link.platform_name}</TableCell>
                    <TableCell>
                      <StatusBadge status={link.status} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {link.status === 'link_detected' ? link.link_attribute : 'Not verified'}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button size="sm" variant="outline" onClick={() => setOpen(link.id)}>
                        Open
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <Empty icon={LinkIcon} title="No backlinks found">
            Link suggestions are created after platform content is generated.
          </Empty>
        )}
        {links.data && <Pager {...links.data} onPage={setPage} />}
      </QueryState>
      <p className="mt-6 text-xs text-muted-foreground">
        Detecting a link does not mean a search engine has indexed the page or will pass ranking value through it.
      </p>
      <Detail id={open} onClose={() => setOpen(null)} />
    </>
  )
}
