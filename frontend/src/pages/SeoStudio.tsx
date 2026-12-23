import { useQueryClient } from '@tanstack/react-query'
import { RefreshCwIcon } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { ArticleBar, ArticleList } from '@/components/ArticleList'
import { BusyButton, CopyButton, PageHeader, QueryState } from '@/components/common'
import { SeoReport } from '@/components/reports'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/context/auth'
import { useAction, useArticle } from '@/hooks/queries'
import { api } from '@/services/api'
import type { Article } from '@/types'

const FIELDS = [
  { key: 'seo_title', label: 'SEO title', regenerate: true },
  { key: 'meta_description', label: 'Meta description', regenerate: true },
  { key: 'slug', label: 'URL slug', regenerate: false },
  { key: 'primary_keyword', label: 'Primary keyword', regenerate: false },
] as const

function Metadata({ article }: { article: Article }) {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const options = { onSuccess: (updated: Article) => queryClient.setQueryData(['article', article.id], updated) }
  const one = useAction((target: string) => api.post<Article>(`/blogs/${article.id}/regenerate-section`, { target }), options)
  const all = useAction(() => api.post<Article>(`/blogs/${article.id}/seo`), { ...options, success: 'SEO details updated' })
  return (
    <div className="grid gap-8 lg:grid-cols-2">
      <section className="space-y-4">
        <div className="rounded-xl border p-5" aria-label="Search result preview">
          <p className="text-xs text-muted-foreground">Example search result. Search engines may show different text.</p>
          <p className="mt-2 text-lg text-sky-700">{article.seo_title || article.title}</p>
          <p className="text-sm text-emerald-700">/{article.slug}</p>
          <p className="mt-1 text-sm">{article.meta_description}</p>
        </div>
        <dl className="divide-y rounded-xl border">
          {FIELDS.map(({ key, label, regenerate }) => (
            <div key={key} className="p-4">
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="mt-0.5 text-sm break-words">{article[key] || 'Not set'}</dd>
              <dd className="mt-2 flex gap-2">
                <CopyButton text={article[key]} size="xs" aria-label={`Copy ${label}`} />
                {regenerate && canEdit && (
                  <BusyButton
                    size="xs"
                    variant="ghost"
                    busy={one.isPending && one.variables === key}
                    disabled={one.isPending || all.isPending}
                    onClick={() => one.mutate(key)}
                  >
                    <RefreshCwIcon /> Regenerate
                  </BusyButton>
                )}
              </dd>
            </div>
          ))}
          <div className="p-4 text-sm">
            <dt className="text-muted-foreground">Secondary keywords</dt>
            <dd className="mt-0.5">{article.secondary_keywords.join(', ') || 'None'}</dd>
          </div>
          <div className="p-4 text-sm">
            <dt className="text-muted-foreground">Featured image alt text</dt>
            <dd className="mt-0.5">{article.seo.featured_image_alt || 'Not set'}</dd>
          </div>
        </dl>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <BusyButton variant="outline" busy={all.isPending} onClick={() => all.mutate()}>
              Regenerate everything
            </BusyButton>
            <Button asChild variant="ghost">
              <Link to={`/writer?article=${article.id}`}>Edit in the writer</Link>
            </Button>
          </div>
        )}
      </section>
      <section>
        <SeoReport article={article} />
      </section>
    </div>
  )
}

export default function SeoStudio() {
  const [params] = useSearchParams()
  const id = params.get('article') ?? ''
  const article = useArticle(id)
  return (
    <>
      <PageHeader
        title="SEO Studio"
        description="Review on-page basics and refine how the article appears in search."
      />
      {id && <ArticleBar id={id} />}
      {id ? (
        <QueryState query={article}>{article.data && <Metadata article={article.data} />}</QueryState>
      ) : (
        <ArticleList />
      )}
    </>
  )
}
