import { useQuery } from '@tanstack/react-query'
import { DownloadIcon } from 'lucide-react'
import { useSearchParams } from 'react-router'
import { ArticleBar, ArticleList } from '@/components/ArticleList'
import { BusyButton, CopyButton, Notice, PageHeader, QueryState, SafeLink } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/context/auth'
import { useAction } from '@/hooks/queries'
import { api } from '@/services/api'
import type { ContentPackage, PackageLink } from '@/types'
import { saveBlob, saveText } from '@/utils/format'

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-4 p-3 text-sm">
      <div className="min-w-0">
        <dt className="text-muted-foreground">{label}</dt>
        <dd className="mt-0.5 break-words">{value || 'Not set'}</dd>
      </div>
      <CopyButton text={value} aria-label={`Copy ${label}`} />
    </div>
  )
}

function Files({ name, title, markdown, html, metadata }: { name: string; title: string; markdown: string; html: string; metadata: object }) {
  return (
    <div className="flex flex-wrap gap-2">
      <CopyButton text={markdown} label="Copy Markdown" />
      <CopyButton text={html} label="Copy HTML" />
      <Button size="sm" variant="outline" onClick={() => saveText(`# ${title}\n\n${markdown}`, `${name}.md`, 'text/markdown')}>
        <DownloadIcon /> Markdown
      </Button>
      <Button size="sm" variant="outline" onClick={() => saveText(html, `${name}.html`, 'text/html')}>
        <DownloadIcon /> HTML
      </Button>
      <Button size="sm" variant="outline" onClick={() => saveText(JSON.stringify(metadata, null, 2), `${name}.json`, 'application/json')}>
        <DownloadIcon /> JSON metadata
      </Button>
    </div>
  )
}

function Links({ links }: { links: PackageLink[] }) {
  if (!links.length) return null
  return (
    <section>
      <h3 className="mb-2 text-sm">Suggested links</h3>
      <ul className="divide-y rounded-xl border text-sm">
        {links.map((link, index) => (
          <li key={index} className="space-y-2 p-3">
            <p>“{link.anchor_text}”</p>
            <p className="text-muted-foreground">
              {link.target_url ?? 'Your article URL, once it is published'}. {link.placement}
            </p>
            <div className="flex gap-2">
              <CopyButton text={link.anchor_text} label="Copy anchor" size="xs" />
              <CopyButton text={link.target_url ?? ''} label="Copy URL" size="xs" />
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Package({ data }: { data: ContentPackage }) {
  const { website, platforms } = data
  const slug = website.slug || 'article'
  const { markdown: _m, html: _h, ...siteMetadata } = website
  return (
    <Tabs defaultValue="website">
      <TabsList className="h-auto max-w-full flex-wrap justify-start">
        <TabsTrigger value="website">My Own Website</TabsTrigger>
        {platforms.map((platform) => (
          <TabsTrigger key={platform.platform_slug} value={platform.platform_slug}>
            {platform.platform}
          </TabsTrigger>
        ))}
      </TabsList>
      <TabsContent value="website" className="max-w-3xl space-y-5 pt-3">
        <Files name={slug} title={website.title} markdown={website.markdown} html={website.html} metadata={siteMetadata} />
        <dl className="divide-y rounded-xl border">
          <Row label="Title" value={website.title} />
          <Row label="SEO title" value={website.seo_title} />
          <Row label="Meta description" value={website.meta_description} />
          <Row label="Slug" value={website.slug} />
          <Row label="Keywords" value={[website.primary_keyword, ...website.secondary_keywords].filter(Boolean).join(', ')} />
          {website.images.map((image, index) => (
            <Row key={index} label={`${image.kind === 'featured' ? 'Featured' : 'In-article'} image alt text`} value={image.alt_text} />
          ))}
        </dl>
        <Links
          links={website.internal_links.map((link) => ({ target_url: link.url, anchor_text: link.anchor_text, placement: link.reason }))}
        />
        {website.external_references.length > 0 && (
          <section className="text-sm">
            <h3 className="mb-2">Sources used in research</h3>
            <ul className="list-disc space-y-1 pl-5">
              {website.external_references.map((source) => (
                <li key={source.url}>
                  <SafeLink href={source.url}>{source.title}</SafeLink>
                </li>
              ))}
            </ul>
          </section>
        )}
      </TabsContent>
      {platforms.map((platform) => {
        const { markdown: _markdown, html: _html, ...metadata } = platform
        return (
          <TabsContent key={platform.platform_slug} value={platform.platform_slug} className="max-w-3xl space-y-5 pt-3">
            <Files
              name={`${slug}-${platform.platform_slug}`}
              title={platform.title}
              markdown={platform.markdown}
              html={platform.html}
              metadata={metadata}
            />
            <Notice title="Before you publish">
              <ul className="list-disc pl-5">
                {platform.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </Notice>
            <dl className="divide-y rounded-xl border">
              <Row label="Title" value={platform.title} />
              {platform.subtitle && <Row label="Subtitle" value={platform.subtitle} />}
              <Row label="Tags" value={platform.tags.join(', ')} />
              {platform.image_instructions && <Row label="Image" value={platform.image_instructions} />}
            </dl>
            <Links links={platform.links} />
            <section className="text-sm">
              <h3 className="mb-2">Steps</h3>
              <ol className="list-decimal space-y-1 pl-5">
                {platform.instructions.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </section>
          </TabsContent>
        )
      })}
    </Tabs>
  )
}

export default function ExportStudio() {
  const { canEdit } = useAuth()
  const [params] = useSearchParams()
  const id = params.get('article') ?? ''
  const content = useQuery({
    queryKey: ['package', id],
    queryFn: () => api.get<ContentPackage>(`/exports/preview/${id}`),
    enabled: !!id,
    staleTime: 0,
  })
  const zip = useAction(async () => {
    const file = await api.post<{ id: string; filename: string }>(`/exports/${id}`)
    saveBlob(await api.blob(`/exports/${file.id}`), file.filename)
  })
  return (
    <>
      <PageHeader
        title="Export & Publishing Studio"
        description="Copy or download everything you need. Downloading never marks content as published."
        actions={
          id && canEdit && (
            <BusyButton busy={zip.isPending} onClick={() => zip.mutate()}>
              <DownloadIcon /> Download ZIP
            </BusyButton>
          )
        }
      />
      {id && <ArticleBar id={id} />}
      {id ? (
        <QueryState query={content}>{content.data && <Package key={id} data={content.data} />}</QueryState>
      ) : (
        <ArticleList />
      )}
    </>
  )
}
