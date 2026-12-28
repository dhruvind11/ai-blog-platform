import { CheckIcon, CircleIcon, Loader2Icon, PauseIcon, XIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { BusyButton, ConfirmButton, Field, Notice, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { isBusy, useAction, usePlatformContent, usePlatforms } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import { api } from '@/services/api'
import type { Article, WorkflowDetail } from '@/types'
import { humanize, splitList } from '@/utils/format'

function Steps({ workflow }: { workflow: WorkflowDetail }) {
  const current = workflow.steps.indexOf(workflow.current_node)
  const finished = ['ready_to_publish', 'completed'].includes(workflow.status)
  // Loop-only nodes are not in the list, so fall back to the last known step.
  const lastLogged = workflow.logs.findLast((log) => workflow.steps.includes(log.node))?.node
  const active = current >= 0 ? current : lastLogged ? workflow.steps.indexOf(lastLogged) : 0
  return (
    <ol className="space-y-1.5 text-sm">
      {workflow.steps.map((step, index) => {
        const done = finished || index < active
        const here = !finished && index === active
        const message = workflow.logs.findLast((log) => log.node === step && log.status === 'completed')?.message
        const Icon = done
          ? CheckIcon
          : !here
            ? CircleIcon
            : workflow.status === 'failed' || workflow.status === 'cancelled' || workflow.status === 'rejected'
              ? XIcon
              : isBusy(workflow.status)
                ? Loader2Icon
                : PauseIcon
        return (
          <li key={step} className={cn('flex gap-2.5', !done && !here && 'text-muted-foreground')} aria-current={here ? 'step' : undefined}>
            <Icon className={cn('mt-0.5 size-4 shrink-0', here && isBusy(workflow.status) && 'animate-spin', done && 'text-primary')} aria-hidden />
            <span className="min-w-0">
              <span className={cn(here && 'font-medium')}>{humanize(step)}</span>
              {message && <span className="block text-xs text-muted-foreground">{message}</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function CheckList({
  options,
  selected,
  onChange,
}: {
  options: { id: string; label: string }[]
  selected: string[]
  onChange: (ids: string[]) => void
}) {
  return (
    <ul className="space-y-2">
      {options.map(({ id, label }) => (
        <li key={id}>
          <label className="flex items-start gap-2 text-sm">
            <Checkbox
              className="mt-0.5"
              checked={selected.includes(id)}
              onCheckedChange={(on) => onChange(on ? [...selected, id] : selected.filter((other) => other !== id))}
            />
            {label}
          </label>
        </li>
      ))}
    </ul>
  )
}

/** Both human review stages: approve, regenerate chosen parts, or reject. */
function Review({ workflow, article, unsaved }: { workflow: WorkflowDetail; article?: Article; unsaved: boolean }) {
  const final = workflow.status === 'awaiting_final_review'
  const platforms = usePlatforms()
  const contents = usePlatformContent(final ? workflow.article_id : null)
  const external = (platforms.data ?? []).filter((p) => p.is_enabled && !p.is_primary)
  const [selected, setSelected] = useState<string[]>([])
  const [parts, setParts] = useState<string[]>([])
  const [mode, setMode] = useState<'approve' | 'regenerate'>('approve')
  const [instructions, setInstructions] = useState('')

  const decide = useAction(
    (action: 'approve' | 'regenerate' | 'reject') =>
      api.post(`/workflows/${workflow.id}/decision`, {
        action,
        instructions: action === 'regenerate' ? instructions : '',
        sections: action === 'regenerate' && !final ? parts : [],
        platform_ids: action === 'regenerate' ? (final ? parts : null) : final ? null : selected,
      }),
    { invalidate: [['workflow', workflow.id], ['workflows'], ['overview']] },
  )
  const regenerable = final
    ? (contents.data ?? []).filter((c) => !c.platform.is_primary).map((c) => ({ id: c.platform.id, label: c.platform.name }))
    : [
        { id: 'title', label: 'Title' },
        { id: 'seo_title', label: 'SEO title' },
        { id: 'meta_description', label: 'Meta description' },
        ...(article?.sections ?? []).map((s) => ({ id: s.key, label: s.heading || 'Introduction' })),
      ]
  return (
    <div className="space-y-4 rounded-xl border-2 border-primary/40 p-4">
      <div>
        <h2>{final ? 'Final review' : 'Your approval'}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {final
            ? 'Check each platform version, then approve to build the content package. Nothing is published for you.'
            : 'Read and edit the article, then approve it to adapt it for the platforms you choose.'}
        </p>
        {final && (
          <Button asChild variant="link" size="sm" className="px-0">
            <Link to={`/platforms?article=${workflow.article_id}`}>Open Platform Content Studio</Link>
          </Button>
        )}
      </div>
      {!final && !!article?.quality.problems && (
        <Notice>
          The quality check has {article.quality.problems} {article.quality.problems === 1 ? 'passage' : 'passages'} to review. See the Quality tab.
        </Notice>
      )}
      {unsaved && <Notice>You have unsaved edits. Save them before you decide.</Notice>}
      {mode === 'approve' ? (
        <>
          {!final && (
            <fieldset>
              <legend className="mb-2 text-sm font-medium">Adapt for these platforms</legend>
              <CheckList options={external.map((p) => ({ id: p.id, label: p.name }))} selected={selected} onChange={setSelected} />
              <p className="mt-2 text-xs text-muted-foreground">
                Pick only the ones that suit this article. Each uses one AI request. Your website version uses none.
              </p>
            </fieldset>
          )}
          <div className="flex flex-wrap gap-2">
            <BusyButton busy={decide.isPending} disabled={unsaved} onClick={() => decide.mutate('approve')}>
              {final ? 'Approve and build package' : 'Approve article'}
            </BusyButton>
            <Button variant="outline" onClick={() => setMode('regenerate')}>
              Regenerate parts
            </Button>
          </div>
        </>
      ) : (
        <>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Regenerate only</legend>
            <CheckList options={regenerable} selected={parts} onChange={setParts} />
          </fieldset>
          <Field label="Instructions (optional)">
            {(props) => (
              <Textarea {...props} rows={2} maxLength={1000} value={instructions} onChange={(event) => setInstructions(event.target.value)} />
            )}
          </Field>
          <div className="flex flex-wrap gap-2">
            <BusyButton busy={decide.isPending} disabled={!parts.length || unsaved} onClick={() => decide.mutate('regenerate')}>
              Regenerate
            </BusyButton>
            <Button variant="outline" onClick={() => setMode('approve')}>
              Back
            </Button>
          </div>
        </>
      )}
      <ConfirmButton
        variant="ghost"
        size="sm"
        title="Reject this article?"
        description="The workflow ends and no platform content is prepared. The article is kept as rejected."
        confirm="Reject article"
        onConfirm={() => decide.mutate('reject')}
      >
        Reject
      </ConfirmButton>
    </div>
  )
}

function Retry({ workflow }: { workflow: WorkflowDetail }) {
  const [urls, setUrls] = useState('')
  const needsSources = workflow.current_node === 'research_validation'
  const retry = useAction(() => api.post(`/workflows/${workflow.id}/retry`, { source_urls: splitList(urls) }), {
    invalidate: [['workflow', workflow.id], ['workflows'], ['overview']],
  })
  return (
    <div className="space-y-3">
      <Notice tone="bad" title="The workflow stopped">
        {workflow.error}
      </Notice>
      {needsSources && (
        <Field
          label="Add source URLs (optional)"
          hint="Two or three trusted pages on this topic work best. Separate with commas, or leave empty to search again."
        >
          {(props) => <Input {...props} value={urls} onChange={(event) => setUrls(event.target.value)} />}
        </Field>
      )}
      <BusyButton busy={retry.isPending} onClick={() => retry.mutate()}>
        Retry from this step
      </BusyButton>
    </div>
  )
}

export function WorkflowPanel({ workflow, article, unsaved = false }: { workflow: WorkflowDetail; article?: Article; unsaved?: boolean }) {
  const { canEdit } = useAuth()
  const cancel = useAction(() => api.post(`/workflows/${workflow.id}/cancel`), {
    invalidate: [['workflow', workflow.id], ['workflows'], ['overview'], ['article']],
  })
  const waiting = workflow.status.startsWith('awaiting')
  return (
    <aside className="space-y-5" aria-label="Workflow">
      {canEdit && waiting && <Review key={workflow.status + workflow.approvals.length} workflow={workflow} article={article} unsaved={unsaved} />}
      {canEdit && workflow.status === 'failed' && <Retry workflow={workflow} />}
      {workflow.status === 'ready_to_publish' && (
        <Notice tone="info" title="The package is ready">
          Publish each version yourself, then record its URL in the{' '}
          <Link className="underline" to="/tracker">
            Publishing Tracker
          </Link>
          . <Link className="underline" to={`/export?article=${workflow.article_id}`}>Open the package</Link>
        </Notice>
      )}
      <section className="space-y-3 rounded-xl border p-4">
        <div className="flex items-center justify-between gap-2" aria-live="polite">
          <h2>Progress</h2>
          <StatusBadge status={workflow.status} />
        </div>
        <Steps workflow={workflow} />
        {canEdit && (isBusy(workflow.status) || waiting) && (
          <ConfirmButton
            variant="ghost"
            size="sm"
            title="Cancel this workflow?"
            description="It stops before the next step. Anything already generated is kept."
            confirm="Cancel workflow"
            onConfirm={() => cancel.mutate()}
          >
            Cancel workflow
          </ConfirmButton>
        )}
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">Execution log</summary>
          <ul className="mt-2 space-y-1.5">
            {workflow.logs.map((log) => (
              <li key={log.id}>
                {new Date(log.created_at).toLocaleTimeString()} {humanize(log.node)} {log.status}
                {log.duration_ms !== null && ` (${(log.duration_ms / 1000).toFixed(1)}s)`}
                {log.message && <span className="text-muted-foreground">: {log.message}</span>}
              </li>
            ))}
          </ul>
        </details>
      </section>
    </aside>
  )
}
