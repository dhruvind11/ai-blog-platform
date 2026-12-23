import { CheckIcon, XIcon } from 'lucide-react'
import { Notice, SafeLink, StatusBadge } from '@/components/common'
import type { Article } from '@/types'
import { humanize } from '@/utils/format'

export function SeoReport({ article }: { article: Article }) {
  const { review, internal_links, suggested_faqs, missing_elements, suggested_keywords } = article.seo
  if (!review) return <p className="text-sm text-muted-foreground">No SEO review yet. Run it to see suggestions.</p>
  const lists: [string, string[] | undefined][] = [
    ['Missing elements', missing_elements],
    ['Suggested FAQs', suggested_faqs],
    ['Suggested keywords', suggested_keywords],
  ]
  return (
    <div className="space-y-5 text-sm">
      <div className="flex items-baseline gap-3">
        <span className="text-3xl font-semibold">{review.score}</span>
        <span className="text-muted-foreground">out of 100. {review.disclaimer}</span>
      </div>
      <ul className="divide-y rounded-xl border">
        {review.checks.map((check) => (
          <li key={check.id} className="flex gap-3 p-3">
            {check.passed ? (
              <CheckIcon className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Passed" />
            ) : (
              <XIcon className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Needs work" />
            )}
            <div>
              <p className="font-medium">{check.label}</p>
              <p className="text-muted-foreground">{check.detail}</p>
            </div>
          </li>
        ))}
      </ul>
      {!!internal_links?.length && (
        <section>
          <h3 className="mb-2">Internal links to add</h3>
          <ul className="space-y-2">
            {internal_links.map((link) => (
              <li key={link.url + link.anchor_text}>
                “{link.anchor_text}” to <SafeLink href={link.url}>{link.title}</SafeLink>
                <span className="block text-muted-foreground">{link.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {lists.map(
        ([title, items]) =>
          !!items?.length && (
            <section key={title}>
              <h3 className="mb-2">{title}</h3>
              <ul className="list-disc space-y-1 pl-5">
                {items.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          ),
      )}
    </div>
  )
}

const ORDER = ['unsupported', 'conflicting', 'outdated', 'needs_review', 'supported', 'common_knowledge']

export function FactReport({ article }: { article: Article }) {
  const { claims, status, counts, note } = article.fact_check
  if (!status) return <p className="text-sm text-muted-foreground">No fact check yet.</p>
  const sorted = [...(claims ?? [])].sort((a, b) => ORDER.indexOf(a.verdict) - ORDER.indexOf(b.verdict))
  return (
    <div className="space-y-4 text-sm">
      {article.fact_check_stale && <Notice>The article changed after this check. Run it again to cover the new text.</Notice>}
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={status} />
        {Object.entries(counts ?? {}).map(([verdict, count]) => (
          <span key={verdict} className="text-muted-foreground">
            {count} {humanize(verdict).toLowerCase()}
          </span>
        ))}
      </div>
      <p className="text-muted-foreground">{note}</p>
      <ul className="divide-y rounded-xl border">
        {sorted.map((claim) => (
          <li key={claim.sentence} className="space-y-1.5 p-3">
            <p>{claim.sentence}</p>
            <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <StatusBadge status={claim.verdict} />
              {claim.facts.length > 0 && `Backed by ${claim.facts.join(', ')}`} {claim.note}
            </p>
          </li>
        ))}
      </ul>
    </div>
  )
}
