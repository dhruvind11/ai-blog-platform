import { useQueryClient } from '@tanstack/react-query'
import { DownloadIcon, GlobeIcon, SparklesIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ArticleBar, ArticleList } from '@/components/ArticleList'
import {
  BusyButton,
  CopyButton,
  Field,
  MarkdownEditor,
  Notice,
  PageHeader,
  Prose,
  QueryState,
  SafeLink,
  StatusBadge,
} from '@/components/common'
import { PublicationForm } from '@/components/PublicationForm'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useAuth } from '@/context/auth'
import { useAction, useArticle, usePlatformContent, usePlatforms } from '@/hooks/queries'
import { cn } from '@/lib/utils'
import { api } from '@/services/api'
import type { Article, Platform, PlatformContent } from '@/types'
import { saveText, splitList } from '@/utils/format'

const LOGO_COLORS: Record<string, string> = {
  blogger: '#c2410c', medium: '#171717', substack: '#c2410c', linkedin: '#0a5cad', tumblr: '#23374f',
  quora: '#a82400', reddit: '#c93a00', hashnode: '#2455e0',
}

/** A lettermark in the platform's colour. Brand logos are trademarks, so none are bundled. */
function PlatformMark({ platform }: { platform: Platform }) {
  return (
    <span
      aria-hidden
      className="grid size-7 shrink-0 place-items-center rounded-md bg-primary text-xs font-semibold text-white dark:text-white"
      style={{ backgroundColor: LOGO_COLORS[platform.slug] ?? '#0c6468' }}
    >
      {platform.is_primary ? <GlobeIcon className="size-4" /> : platform.name[0]}
    </span>
  )
}

function Extras({ content }: { content: PlatformContent }) {
  const { extras, platform } = content
  return (
    <dl className="space-y-3 text-sm">
      {extras.meta_description && (
        <div>
          <dt className="font-medium">Meta description</dt>
          <dd className="text-muted-foreground">{extras.meta_description}</dd>
        </div>
      )}
      {!!extras.target_questions?.length && platform.slug === 'quora' && (
        <div>
          <dt className="font-medium">Questions to look for</dt>
          {extras.target_questions.map((question) => (
            <dd key={question} className="text-muted-foreground">
              {question}
            </dd>
          ))}
        </div>
      )}
      {!!extras.communities?.length && platform.slug === 'reddit' && (
        <div>
          <dt className="font-medium">Communities to review (unverified)</dt>
          {extras.communities.map((community) => (
            <dd key={community.name} className="text-muted-foreground">
              {community.name}: {community.reason}
            </dd>
          ))}
        </div>
      )}
      {extras.image_suggestion && (
        <div>
          <dt className="font-medium">Image suggestion</dt>
          <dd className="text-muted-foreground">{extras.image_suggestion}</dd>
        </div>
      )}
      {extras.call_to_action && (
        <div>
          <dt className="font-medium">Call to action</dt>
          <dd className="text-muted-foreground">{extras.call_to_action}</dd>
        </div>
      )}
    </dl>
  )
}

function PlatformEditor({ article, platform, content }: { article: Article; platform: Platform; content?: PlatformContent }) {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const [title, setTitle] = useState(content?.title ?? '')
  const [subtitle, setSubtitle] = useState(content?.subtitle ?? '')
  const [body, setBody] = useState(content?.body_markdown ?? '')
  const [tags, setTags] = useState(content?.tags.join(', ') ?? '')
  const [instructions, setInstructions] = useState('')
  const key = ['platform-content', article.id]
  const options = {
    invalidate: [key, ['tracker'], ['overview'], ['package']],
  }
  const generate = useAction(
    () => api.post<PlatformContent>(`/platforms/${platform.id}/generate`, { article_id: article.id, instructions }),
    { ...options, success: `${platform.name} version generated` },
  )
  const save = useAction(
    () => api.put(`/platform-content/${content?.id}`, {
      title,
      subtitle,
      tags: splitList(tags),
      ...(!platform.is_primary && { body_markdown: body }),
    }),
    { ...options, success: 'Saved' },
  )
  const approve = useAction(() => api.post(`/platform-content/${content?.id}/approve`), { ...options, success: 'Approved for publishing' })

  const dirty =
    !!content &&
    (title !== content.title ||
      subtitle !== content.subtitle ||
      body !== content.body_markdown ||
      tags !== content.tags.join(', '))
  const finalBody = (platform.is_primary ? article.content_markdown : body).replaceAll(
    '{{ARTICLE_URL}}',
    article.website_url ?? '{{ARTICLE_URL}}',
  )
  const published = content?.publication_status === 'published'
  const readable = content && ['generated', 'approved'].includes(content.generation_status)

  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <PlatformMark platform={platform} />
        <h2 className="text-lg">{platform.name}</h2>
        {content && <StatusBadge status={content.generation_status} />}
        {content && readable && <StatusBadge status={content.publication_status} />}
        {platform.url && (
          <span className="text-sm text-muted-foreground">
            <SafeLink href={platform.url} icon>
              Open site
            </SafeLink>
          </span>
        )}
      </div>

      {content?.skip_reason && <Notice title="The AI suggests skipping this platform">{content.skip_reason}</Notice>}
      {!!content?.warnings.length && (
        <Notice title="Check before publishing">
          <ul className="list-disc pl-5">
            {content.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Notice>
      )}

      {readable ? (
        <>
          <Field label="Title">
            {(props) => <Input {...props} value={title} readOnly={!canEdit} onChange={(event) => setTitle(event.target.value)} />}
          </Field>
          {!platform.is_primary && (
            <Field label="Subtitle">
              {(props) => <Input {...props} value={subtitle} readOnly={!canEdit} onChange={(event) => setSubtitle(event.target.value)} />}
            </Field>
          )}
          {platform.is_primary ? (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">
                This is your original article.{' '}
                <Link className="underline" to={`/writer?article=${article.id}`}>
                  Edit it in the writer
                </Link>
                .
              </p>
              <div className="max-h-[32rem] overflow-y-auto rounded-lg border p-5">
                <Prose>{article.content_markdown}</Prose>
              </div>
            </div>
          ) : (
            <MarkdownEditor label={`${platform.name} content`} value={body} onChange={setBody} readOnly={!canEdit} rows={18} />
          )}
          {finalBody.includes('{{ARTICLE_URL}}') && (
            <p className="text-xs text-muted-foreground">
              {'{{ARTICLE_URL}}'} is replaced with your article's address once you record its publication on your own website.
            </p>
          )}
          <Field label="Tags" hint="Separate with commas.">
            {(props) => <Input {...props} value={tags} readOnly={!canEdit} onChange={(event) => setTags(event.target.value)} />}
          </Field>
          <div className="flex flex-wrap gap-2">
            {canEdit && (
              <>
                <BusyButton busy={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>
                  Save
                </BusyButton>
                {content.generation_status === 'generated' && (
                  <BusyButton variant="outline" busy={approve.isPending} disabled={dirty} onClick={() => approve.mutate()}>
                    Approve
                  </BusyButton>
                )}
              </>
            )}
            <CopyButton size="default" text={title} label="Copy title" />
            <CopyButton size="default" text={finalBody} label="Copy content" />
            <Button
              variant="outline"
              onClick={() => saveText(`# ${title}\n\n${finalBody}`, `${article.slug || 'article'}-${platform.slug}.md`, 'text/markdown')}
            >
              <DownloadIcon /> Download
            </Button>
            <Button asChild variant="ghost">
              <Link to={`/backlinks?article=${article.id}`}>Suggested backlinks</Link>
            </Button>
          </div>
          <Extras content={content} />
        </>
      ) : (
        !content?.skip_reason && (
          <p className="text-sm text-muted-foreground">
            {content?.generation_status === 'failed' ? 'Generation failed. Try again.' : `No ${platform.name} version yet.`}
          </p>
        )
      )}

      {canEdit && !published && (
        <section className="space-y-3 rounded-xl border p-4">
          {!platform.is_primary && (
            <Field label="Instructions for the AI (optional)">
              {(props) => (
                <Input {...props} maxLength={1000} value={instructions} onChange={(event) => setInstructions(event.target.value)} />
              )}
            </Field>
          )}
          <BusyButton
            variant={readable ? 'outline' : 'default'}
            busy={generate.isPending}
            disabled={article.status !== 'approved' || !platform.is_enabled || dirty}
            onClick={() => generate.mutate(undefined, { onSuccess: () => queryClient.invalidateQueries({ queryKey: key }) })}
          >
            <SparklesIcon /> {platform.is_primary ? 'Prepare website version' : readable ? 'Regenerate this version' : 'Generate this version'}
          </BusyButton>
          {article.status !== 'approved' && <p className="text-xs text-muted-foreground">Approve the original article first.</p>}
          {!platform.is_enabled && <p className="text-xs text-muted-foreground">This platform is disabled in AI Settings.</p>}
          {readable && !platform.is_primary && (
            <p className="text-xs text-muted-foreground">Regenerating replaces the current text, including your edits.</p>
          )}
        </section>
      )}

      <section className="grid gap-6 text-sm sm:grid-cols-2">
        <div>
          <h3 className="mb-2">How to publish</h3>
          <ol className="list-decimal space-y-1 pl-5">
            {platform.publishing_instructions.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </div>
        <div>
          <h3 className="mb-2">Rules to check</h3>
          <ul className="list-disc space-y-1 pl-5">
            {platform.compliance_warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
            <li>Platform rules change. Check the current policy before posting.</li>
          </ul>
        </div>
      </section>

      {canEdit && content && readable && (
        <section className="rounded-xl border p-4">
          <h3 className="mb-3">Publication</h3>
          <PublicationForm key={content.updated_at} content={content} />
        </section>
      )}
    </div>
  )
}

export default function PlatformStudio() {
  const [params, setParams] = useSearchParams()
  const articleId = params.get('article') ?? ''
  const article = useArticle(articleId)
  const platforms = usePlatforms()
  const contents = usePlatformContent(articleId)
  const byPlatform = new Map(contents.data?.map((content) => [content.platform.id, content]))
  const selected = platforms.data?.find((p) => p.slug === params.get('platform')) ?? platforms.data?.[0]
  const content = selected && byPlatform.get(selected.id)

  return (
    <>
      <PageHeader
        title="Platform Content Studio"
        description="Prepare a version written for each platform. You publish every one yourself."
      />
      {articleId && <ArticleBar id={articleId} />}
      {articleId ? (
        <QueryState query={article}>
          <QueryState query={contents}>
            <div className="grid gap-8 lg:grid-cols-[15rem_minmax(0,1fr)]">
              <nav aria-label="Platforms" className="grid h-fit gap-1 sm:grid-cols-3 lg:grid-cols-1">
                {platforms.data?.map((platform) => {
                  const item = byPlatform.get(platform.id)
                  return (
                    <button
                      key={platform.id}
                      type="button"
                      aria-current={platform.id === selected?.id ? 'true' : undefined}
                      onClick={() => setParams({ article: articleId, platform: platform.slug })}
                      className={cn(
                        'flex items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
                        platform.id === selected?.id ? 'bg-muted font-medium' : 'hover:bg-muted/60',
                        !platform.is_enabled && 'opacity-60',
                      )}
                    >
                      <PlatformMark platform={platform} />
                      <span className="min-w-0">
                        <span className="block truncate">{platform.name}</span>
                        <span className="block text-xs font-normal text-muted-foreground">
                          {!platform.is_enabled
                            ? 'Disabled'
                            : !item || item.generation_status === 'pending'
                              ? 'Not started'
                              : item.publication_status === 'not_ready'
                                ? 'Needs approval'
                                : item.publication_status.replaceAll('_', ' ')}
                        </span>
                      </span>
                    </button>
                  )
                })}
              </nav>
              {article.data && selected && (
                <PlatformEditor
                  key={`${articleId}-${selected.id}-${content?.updated_at}`}
                  article={article.data}
                  platform={selected}
                  content={content}
                />
              )}
            </div>
          </QueryState>
        </QueryState>
      ) : (
        <ArticleList />
      )}
    </>
  )
}
