import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { PenLineIcon, RefreshCwIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'
import { BusyButton, Choice, Empty, Field, MarkdownEditor, PageHeader, QueryState, StatusBadge } from '@/components/common'
import { FactReport, QualityReport, SeoReport } from '@/components/reports'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { isBusy, useAction, useArticle, usePreferences, useWorkflow, useWorkflows } from '@/hooks/queries'
import { WorkflowPanel } from '@/components/WorkflowPanel'
import { api } from '@/services/api'
import type { Article, Preferences, Topic, Workflow } from '@/types'
import { splitList, timeAgo } from '@/utils/format'

const briefSchema = z.object({
  tone: z.string().min(2, 'Describe the tone.').max(100),
  language: z.string().min(2, 'Enter a language.').max(50),
  target_words: z
    .number({ error: 'Enter a number.' })
    .int()
    .min(400, 'Use at least 400 words.')
    .max(3000, 'Use at most 3,000 words.'),
  target_audience: z.string().max(300),
  category: z.string().max(100),
  primary_keyword: z.string().max(200),
  secondary_keywords: z.string(),
  source_urls: z
    .string()
    .refine((value) => splitList(value).every((url) => /^https?:\/\/\S+$/.test(url)), 'Every line must be a web address.'),
})
type Brief = z.infer<typeof briefSchema>

function BriefForm({ topic, preferences }: { topic: Topic; preferences: Preferences }) {
  const navigate = useNavigate()
  const form = useForm<Brief>({
    resolver: zodResolver(briefSchema),
    defaultValues: {
      tone: preferences.default_tone,
      language: preferences.default_language,
      target_words: 1200,
      target_audience: topic.target_audience || preferences.default_audience,
      category: topic.category,
      primary_keyword: topic.primary_keyword,
      secondary_keywords: topic.secondary_keywords.join(', '),
      source_urls: '',
    },
  })
  const start = useAction(
    (values: Brief) =>
      api.post<Workflow>('/blogs/generate', {
        ...values,
        topic_id: topic.id,
        secondary_keywords: splitList(values.secondary_keywords),
        source_urls: splitList(values.source_urls),
      }),
    {
      invalidate: [['workflows'], ['overview'], ['topics']],
      onSuccess: (workflow) => navigate(`/writer?workflow=${workflow.id}`, { replace: true }),
    },
  )
  const { errors } = form.formState
  return (
    <>
      <PageHeader title={topic.title} description={topic.summary} />
      <form noValidate className="max-w-3xl space-y-5" onSubmit={form.handleSubmit((values) => start.mutate(values))}>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Tone" error={errors.tone?.message}>
            {(props) => <Input {...props} {...form.register('tone')} />}
          </Field>
          <Field label="Length in words" error={errors.target_words?.message}>
            {(props) => (
              <Input {...props} type="number" step={100} {...form.register('target_words', { valueAsNumber: true })} />
            )}
          </Field>
          <Field label="Target audience">{(props) => <Input {...props} {...form.register('target_audience')} />}</Field>
          <Field label="Language" error={errors.language?.message}>
            {(props) => <Input {...props} {...form.register('language')} />}
          </Field>
          <Field label="Primary keyword">{(props) => <Input {...props} {...form.register('primary_keyword')} />}</Field>
          <Field label="Category">{(props) => <Input {...props} {...form.register('category')} />}</Field>
        </div>
        <Field label="Secondary keywords" hint="Separate with commas.">
          {(props) => <Input {...props} {...form.register('secondary_keywords')} />}
        </Field>
        <Field
          label="Source URLs (recommended)"
          error={errors.source_urls?.message}
          hint="One per line. Pages you trust lead to better facts than automatic discovery."
        >
          {(props) => <Textarea {...props} rows={3} {...form.register('source_urls')} />}
        </Field>
        <BusyButton type="submit" size="lg" busy={start.isPending}>
          Start writing
        </BusyButton>
      </form>
    </>
  )
}

const EDITABLE = ['title', 'content_markdown', 'seo_title', 'meta_description', 'slug', 'primary_keyword', 'category'] as const
type Draft = Pick<Article, (typeof EDITABLE)[number]>
const pick = (article: Article) => Object.fromEntries(EDITABLE.map((key) => [key, article[key]])) as Draft

interface EditorProps {
  article: Article
  locked: boolean
  canApprove: boolean
  onDirty: (dirty: boolean) => void
}

function Editor({ article, locked, canApprove, onDirty }: EditorProps) {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState<Draft>(() => pick(article))
  const [base, setBase] = useState(article)
  // Pick up changes made by the workflow, but never overwrite unsaved typing.
  if (article.updated_at !== base.updated_at) {
    if (EDITABLE.every((key) => draft[key] === base[key])) setDraft(pick(article))
    setBase(article)
  }
  const [target, setTarget] = useState('introduction')
  const [instructions, setInstructions] = useState('')
  const dirty = EDITABLE.some((key) => draft[key] !== article[key])
  useEffect(() => {
    onDirty(dirty)
    return () => onDirty(false)
  }, [dirty, onDirty])
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const options = {
    invalidate: [['articles'], ['overview']],
    onSuccess: (updated: Article) => {
      queryClient.setQueryData(['article', article.id], updated)
      setDraft(pick(updated))
    },
  }
  const url = `/blogs/${article.id}`
  const save = useAction(() => {
    const changes = Object.fromEntries(EDITABLE.filter((key) => draft[key] !== article[key]).map((key) => [key, draft[key]]))
    return api.put<Article>(url, changes)
  }, { ...options, success: 'Saved' })
  const regenerate = useAction(
    () => api.post<Article>(`${url}/regenerate-section`, { target, instructions }),
    { ...options, success: 'Section regenerated' },
  )
  const seo = useAction(() => api.post<Article>(`${url}/seo`), { ...options, success: 'SEO details updated' })
  const factCheck = useAction(() => api.post<Article>(`${url}/fact-check`), { ...options, success: 'Fact check finished' })
  const quality = useAction(() => api.post<Article>(`${url}/quality`), { ...options, success: 'Quality check finished' })
  const questions = useAction(() => api.post<Article>(`${url}/quality/questions`), { ...options, success: 'Reader questions checked' })
  const fix = useAction(() => api.post<Article>(`${url}/quality/fix`), options)
  const approve = useAction(() => api.post<Article>(`${url}/approve`), { ...options, success: 'Article approved' })

  const working = regenerate.isPending || seo.isPending || factCheck.isPending || quality.isPending || fix.isPending || questions.isPending
  const set = (key: keyof Draft) => (value: string) => setDraft((current) => ({ ...current, [key]: value }))
  const text = (key: keyof Draft) => ({
    value: draft[key],
    readOnly: locked,
    onChange: (event: { target: { value: string } }) => set(key)(event.target.value),
  })
  return (
    <div className="min-w-0 space-y-5">
      <Field label="Title">{(props) => <Input {...props} className="h-10 text-base font-medium" {...text('title')} />}</Field>
      <div className="flex flex-wrap items-center gap-2">
        <BusyButton busy={save.isPending} disabled={!dirty || locked || working} onClick={() => save.mutate()}>
          Save changes
        </BusyButton>
        {dirty && (
          <Button variant="ghost" onClick={() => setDraft(pick(article))}>
            Discard
          </Button>
        )}
        <span className="text-sm text-muted-foreground">
          {article.word_count.toLocaleString()} words, {dirty ? 'unsaved changes' : `saved ${timeAgo(article.updated_at)}`}
          {article.written_by && `, first draft by ${article.written_by}`}
        </span>
        {article.website_url && (
          <a href={article.website_url} target="_blank" rel="noreferrer" className="text-sm underline">
            Live page
          </a>
        )}
      </div>
      <Tabs defaultValue="article">
        <TabsList className="max-w-full overflow-x-auto">
          <TabsTrigger value="article">Article</TabsTrigger>
          <TabsTrigger value="seo">SEO</TabsTrigger>
          <TabsTrigger value="facts">Fact check</TabsTrigger>
          <TabsTrigger value="quality">Quality{article.quality.problems ? ` (${article.quality.problems})` : ''}</TabsTrigger>
        </TabsList>
        <TabsContent value="article" className="space-y-5 pt-2">
          <MarkdownEditor label="Article body" value={draft.content_markdown} onChange={set('content_markdown')} readOnly={locked} />
          {!locked && (
            <section className="space-y-3 rounded-xl border p-4">
              <h2 className="text-sm">Regenerate one part</h2>
              <div className="flex flex-wrap items-start gap-2">
                <Choice
                  label="Part to regenerate"
                  value={target}
                  onChange={setTarget}
                  className="w-56"
                  options={[
                    { value: 'title', label: 'Title' },
                    ...article.sections.map((s) => ({ value: s.key, label: s.heading || 'Introduction' })),
                  ]}
                />
                <Input
                  aria-label="Instructions"
                  placeholder="Instructions, such as: add a budget example"
                  className="min-w-52 flex-1"
                  maxLength={1000}
                  value={instructions}
                  onChange={(event) => setInstructions(event.target.value)}
                />
                <BusyButton variant="outline" busy={regenerate.isPending} disabled={dirty || working} onClick={() => regenerate.mutate()}>
                  <RefreshCwIcon /> Regenerate
                </BusyButton>
              </div>
              <p className="text-xs text-muted-foreground">
                {dirty ? 'Save your changes first.' : 'Only this part is sent to the AI and replaced.'}
              </p>
            </section>
          )}
        </TabsContent>
        <TabsContent value="seo" className="space-y-5 pt-2">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="SEO title" hint={`${draft.seo_title.length} characters, 30 to 60 recommended`}>
              {(props) => <Input {...props} {...text('seo_title')} />}
            </Field>
            <Field label="URL slug">{(props) => <Input {...props} {...text('slug')} />}</Field>
            <Field label="Meta description" className="sm:col-span-2" hint={`${draft.meta_description.length} characters, 110 to 155 recommended`}>
              {(props) => <Textarea {...props} rows={2} {...text('meta_description')} />}
            </Field>
            <Field label="Primary keyword">{(props) => <Input {...props} {...text('primary_keyword')} />}</Field>
            <Field label="Category">{(props) => <Input {...props} {...text('category')} />}</Field>
          </div>
          {!locked && (
            <BusyButton variant="outline" busy={seo.isPending} disabled={dirty || working} onClick={() => seo.mutate()}>
              Generate SEO details again
            </BusyButton>
          )}
          <SeoReport article={article} />
        </TabsContent>
        <TabsContent value="facts" className="space-y-5 pt-2">
          {!locked && (
            <BusyButton variant="outline" busy={factCheck.isPending} disabled={dirty || working} onClick={() => factCheck.mutate()}>
              Check facts again
            </BusyButton>
          )}
          <FactReport article={article} />
          {article.research_id && (
            <Button asChild variant="link" className="px-0">
              <Link to={`/research/${article.research_id}`}>See the research behind this article</Link>
            </Button>
          )}
        </TabsContent>
        <TabsContent value="quality" className="space-y-5 pt-2">
          {!locked && (
            <div className="space-y-2">
              <div className="flex flex-wrap gap-2">
                <BusyButton busy={fix.isPending} disabled={dirty || working} onClick={() => fix.mutate()}>
                  Fix with AI
                </BusyButton>
                <BusyButton variant="outline" busy={quality.isPending} disabled={dirty || working} onClick={() => quality.mutate()}>
                  Check again
                </BusyButton>
                <BusyButton variant="outline" busy={questions.isPending} disabled={dirty || working} onClick={() => questions.mutate()}>
                  Check reader questions
                </BusyButton>
              </div>
              <p className="text-xs text-muted-foreground">
                {dirty
                  ? 'Save your changes first.'
                  : 'Fix with AI edits only the flagged passages, including fact check and SEO problems. It undoes edits that do not help. Checking again uses no AI. Checking reader questions uses one request.'}
              </p>
            </div>
          )}
          <QualityReport article={article} />
        </TabsContent>
      </Tabs>
      {!locked && canApprove && (
        <BusyButton busy={approve.isPending} disabled={dirty} onClick={() => approve.mutate()}>
          Approve article
        </BusyButton>
      )}
    </div>
  )
}

function Workspace({ workflowId, articleId }: { workflowId: string | null; articleId: string | null }) {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const [dirty, setDirty] = useState(false)
  const linked = useArticle(articleId)
  const workflow = useWorkflow(workflowId ?? linked.data?.workflow_id)
  const article = useArticle(articleId ?? workflow.data?.article_id)
  const status = workflow.data?.status
  const busy = isBusy(status)

  // Reload results whenever the workflow pauses or finishes.
  const previous = useRef(status)
  useEffect(() => {
    if (previous.current !== status) {
      previous.current = status
      for (const key of ['article', 'platform-content', 'overview']) queryClient.invalidateQueries({ queryKey: [key] })
    }
  }, [status, queryClient])

  return (
    <QueryState query={articleId ? article : workflow}>
      <PageHeader
        title={article.data?.title ?? workflow.data?.topic_title ?? 'Article'}
        actions={article.data && <StatusBadge status={article.data.status} />}
      />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {article.data ? (
          <Editor
            key={article.data.id}
            article={article.data}
            locked={!canEdit || busy}
            canApprove={article.data.status === 'draft' && status === 'cancelled'}
            onDirty={setDirty}
          />
        ) : (
          <div className="rounded-xl border border-dashed p-8 text-sm text-muted-foreground">
            {status === 'failed' || status === 'cancelled'
              ? 'The workflow stopped before a draft was written.'
              : 'Researching and writing. The draft appears here when it is ready, and you can leave this page in the meantime.'}
          </div>
        )}
        {workflow.data && <WorkflowPanel workflow={workflow.data} article={article.data} unsaved={dirty} />}
      </div>
    </QueryState>
  )
}

function Start() {
  const workflows = useWorkflows(20)
  return (
    <>
      <PageHeader title="AI Blog Writer" description="Every blog starts from a topic and pauses for your approval." />
      <QueryState query={workflows}>
        {workflows.data?.items.length ? (
          <ul className="divide-y rounded-xl border">
            {workflows.data.items.map((workflow) => (
              <li key={workflow.id}>
                <Link to={`/writer?workflow=${workflow.id}`} className="flex items-center justify-between gap-4 p-4 text-sm hover:bg-muted/50">
                  <span className="min-w-0 truncate font-medium">{workflow.topic_title}</span>
                  <span className="flex shrink-0 items-center gap-3">
                    <time className="text-xs text-muted-foreground">{timeAgo(workflow.created_at)}</time>
                    <StatusBadge status={workflow.status} />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <Empty icon={PenLineIcon} title="No blogs in progress">
            <Link to="/topics" className="underline">
              Choose a topic
            </Link>{' '}
            to start writing.
          </Empty>
        )}
      </QueryState>
    </>
  )
}

export default function Writer() {
  const [params] = useSearchParams()
  const topicId = params.get('topic')
  const workflowId = params.get('workflow')
  const articleId = params.get('article')
  const topic = useQuery({
    queryKey: ['topic', topicId],
    queryFn: () => api.get<Topic>(`/topics/${topicId}`),
    enabled: !!topicId,
  })
  const preferences = usePreferences()
  if (workflowId || articleId) return <Workspace key={workflowId ?? articleId} workflowId={workflowId} articleId={articleId} />
  if (topicId) {
    return (
      <QueryState query={topic}>
        {topic.data && preferences.data && <BriefForm key={topicId} topic={topic.data} preferences={preferences.data} />}
      </QueryState>
    )
  }
  return <Start />
}
