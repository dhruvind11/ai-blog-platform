import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery } from '@tanstack/react-query'
import { LightbulbIcon, PlusIcon, SparklesIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router'
import { z } from 'zod'
import {
  BusyButton,
  Choice,
  ConfirmButton,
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
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { useAction, usePreferences, useSettings } from '@/hooks/queries'
import { api, query } from '@/services/api'
import type { Page, Topic } from '@/types'
import { splitList } from '@/utils/format'

const discoverSchema = z.object({
  niche: z.string().min(2, 'Describe your niche in a few words.').max(200),
  audience: z.string().max(300),
  count: z.number({ error: 'Enter a number.' }).int().min(1, 'Choose 1 to 12.').max(12, 'Choose 1 to 12.'),
})

const topicSchema = z.object({
  title: z.string().min(3, 'Use at least 3 characters.').max(300),
  summary: z.string().max(3000),
  category: z.string().max(100),
  target_audience: z.string().max(300),
  primary_keyword: z.string().max(200),
  secondary_keywords: z.string(),
})
type TopicForm = z.infer<typeof topicSchema>

function TopicDialog({ topic, children }: { topic?: Topic; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const form = useForm<TopicForm>({
    resolver: zodResolver(topicSchema),
    values: {
      title: topic?.title ?? '',
      summary: topic?.summary ?? '',
      category: topic?.category ?? '',
      target_audience: topic?.target_audience ?? '',
      primary_keyword: topic?.primary_keyword ?? '',
      secondary_keywords: topic?.secondary_keywords.join(', ') ?? '',
    },
  })
  const save = useAction(
    (values: TopicForm) => {
      const body = { ...values, secondary_keywords: splitList(values.secondary_keywords) }
      return topic ? api.put(`/topics/${topic.id}`, body) : api.post('/topics', body)
    },
    {
      invalidate: [['topics']],
      success: 'Topic saved',
      onSuccess: () => {
        setOpen(false)
        if (!topic) form.reset()
      },
    },
  )
  const { errors } = form.formState
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className="max-h-[90svh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{topic ? 'Edit topic' : 'Add a topic'}</DialogTitle>
        </DialogHeader>
        <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => save.mutate(values))}>
          <Field label="Title" error={errors.title?.message}>
            {(props) => <Input {...props} {...form.register('title')} />}
          </Field>
          <Field label="Summary">{(props) => <Textarea {...props} rows={3} {...form.register('summary')} />}</Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Category">{(props) => <Input {...props} {...form.register('category')} />}</Field>
            <Field label="Audience">{(props) => <Input {...props} {...form.register('target_audience')} />}</Field>
            <Field label="Primary keyword">{(props) => <Input {...props} {...form.register('primary_keyword')} />}</Field>
            <Field label="Secondary keywords" hint="Separate with commas.">
              {(props) => <Input {...props} {...form.register('secondary_keywords')} />}
            </Field>
          </div>
          <BusyButton type="submit" busy={save.isPending}>
            Save topic
          </BusyButton>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function DiscoverForm() {
  const preferences = usePreferences()
  const settings = useSettings()
  const form = useForm<z.infer<typeof discoverSchema>>({
    resolver: zodResolver(discoverSchema),
    defaultValues: { niche: '', audience: '', count: 6 },
  })
  const discover = useAction(
    (values: z.infer<typeof discoverSchema>) =>
      api.post<Topic[]>('/topics/discover', {
        ...values,
        audience: values.audience || preferences.data?.default_audience || '',
        language: preferences.data?.default_language ?? 'English',
      }),
    { invalidate: [['topics'], ['overview']], success: 'New topics added' },
  )
  const { errors } = form.formState
  return (
    <section className="mb-8 rounded-xl border bg-card p-5">
      <form
        noValidate
        onSubmit={form.handleSubmit((values) => discover.mutate(values))}
        className="grid items-start gap-4 sm:grid-cols-[2fr_2fr_6rem_auto]"
      >
        <Field label="Niche" error={errors.niche?.message}>
          {(props) => <Input {...props} placeholder="Sustainable home gardening" {...form.register('niche')} />}
        </Field>
        <Field label="Audience (optional)">
          {(props) => <Input {...props} placeholder="First-time gardeners" {...form.register('audience')} />}
        </Field>
        <Field label="Topics" error={errors.count?.message}>
          {(props) => <Input {...props} type="number" min={1} max={12} {...form.register('count', { valueAsNumber: true })} />}
        </Field>
        <BusyButton type="submit" busy={discover.isPending} className="sm:mt-5">
          <SparklesIcon /> Discover
        </BusyButton>
      </form>
      {discover.isPending && (
        <p className="mt-3 text-sm text-muted-foreground" role="status">
          Reading recent headlines, then suggesting topics. This can take up to a minute.
        </p>
      )}
      {settings.data && !settings.data.web_search_configured && (
        <p className="mt-3 text-xs text-muted-foreground">
          Using free news and discussion sources only. Set TAVILY_API_KEY on the backend for wider web coverage.
        </p>
      )}
    </section>
  )
}

export default function Topics() {
  const { canEdit } = useAuth()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState(1)
  const topics = useQuery({
    queryKey: ['topics', q, status, page],
    queryFn: () => api.get<Page<Topic>>(`/topics${query({ q, status: status === 'all' ? '' : status, page })}`),
    placeholderData: (previous) => previous,
  })
  const update = useAction(
    ({ id, ...body }: { id: string; status: string }) => api.put(`/topics/${id}`, body),
    { invalidate: [['topics']] },
  )
  const remove = useAction((id: string) => api.delete(`/topics/${id}`), {
    invalidate: [['topics'], ['overview']],
    success: 'Topic deleted',
  })

  return (
    <>
      <PageHeader
        title="Topic Research"
        description="Find topics from recent headlines, review them, then turn the best ones into blogs."
        actions={
          canEdit && (
            <TopicDialog>
              <Button variant="outline">
                <PlusIcon /> Add your own
              </Button>
            </TopicDialog>
          )
        }
      />
      {canEdit && <DiscoverForm />}
      <div className="mb-4 flex flex-wrap gap-2">
        <Input
          aria-label="Search topics"
          placeholder="Search topics"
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
          options={[
            { value: 'all', label: 'All topics' },
            { value: 'suggested', label: 'Suggested' },
            { value: 'selected', label: 'Selected' },
            { value: 'archived', label: 'Archived' },
          ]}
        />
      </div>
      <QueryState query={topics}>
        {topics.data?.items.length ? (
          <ul className="space-y-3">
            {topics.data.items.map((topic) => (
              <li key={topic.id} className="rounded-xl border p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1 basis-80">
                    <h2 className="text-balance">{topic.title}</h2>
                    <p className="mt-1 text-sm text-muted-foreground">{topic.summary}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={topic.status} />
                    {topic.research_status && (
                      <StatusBadge status={topic.research_status} label={`Research ${topic.research_status}`} />
                    )}
                  </div>
                </div>
                <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm">
                  {[
                    ['Keyword', topic.primary_keyword],
                    ['Related', topic.secondary_keywords.join(', ')],
                    ['Intent', topic.search_intent],
                    ['Audience', topic.target_audience],
                    ['Category', topic.category],
                  ].map(
                    ([term, value]) =>
                      value && (
                        <div key={term} className="flex gap-1.5">
                          <dt className="text-muted-foreground">{term}</dt>
                          <dd>{value}</dd>
                        </div>
                      ),
                  )}
                </dl>
                {(topic.questions.length > 0 || topic.source_urls.length > 0) && (
                  <details className="mt-3 text-sm">
                    <summary className="cursor-pointer text-muted-foreground">
                      Questions ({topic.questions.length}) and sources ({topic.source_urls.length})
                    </summary>
                    <div className="mt-2 grid gap-4 sm:grid-cols-2">
                      <ul className="list-disc space-y-1 pl-4">
                        {topic.questions.map((question) => (
                          <li key={question}>{question}</li>
                        ))}
                      </ul>
                      <ul className="space-y-1">
                        {topic.source_urls.map((source) => (
                          <li key={source.url}>
                            <SafeLink href={source.url}>{source.title}</SafeLink>{' '}
                            <span className="text-muted-foreground">
                              {source.publisher}, {source.date}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </details>
                )}
                {canEdit && (
                  <div className="mt-4 flex flex-wrap gap-2">
                    <Button asChild size="sm">
                      <Link to={`/writer?topic=${topic.id}`}>Generate blog</Link>
                    </Button>
                    {topic.article_id && (
                      <Button asChild size="sm" variant="outline">
                        <Link to={`/writer?article=${topic.article_id}`}>Open latest blog</Link>
                      </Button>
                    )}
                    <TopicDialog topic={topic}>
                      <Button size="sm" variant="ghost">
                        Edit
                      </Button>
                    </TopicDialog>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => update.mutate({ id: topic.id, status: topic.status === 'archived' ? 'suggested' : 'archived' })}
                    >
                      {topic.status === 'archived' ? 'Restore' : 'Archive'}
                    </Button>
                    <ConfirmButton
                      size="sm"
                      variant="ghost"
                      title="Delete this topic?"
                      description="Research and blogs made from it are kept."
                      confirm="Delete topic"
                      onConfirm={() => remove.mutate(topic.id)}
                    >
                      <Trash2Icon /> Delete
                    </ConfirmButton>
                  </div>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <Empty icon={LightbulbIcon} title={q || status !== 'all' ? 'No topics match' : 'No topics yet'}>
            {q || status !== 'all' ? 'Try a different search or filter.' : 'Enter your niche above to get suggestions.'}
          </Empty>
        )}
        {topics.data && <Pager {...topics.data} onPage={setPage} />}
      </QueryState>
      {topics.data?.items.some((t) => t.status === 'suggested' && !t.source_urls.length) && (
        <div className="mt-4">
          <Notice tone="info">
            Topics without sources are evergreen ideas, not evidence of a trend. Add source URLs when you generate the blog.
          </Notice>
        </div>
      )}
    </>
  )
}
