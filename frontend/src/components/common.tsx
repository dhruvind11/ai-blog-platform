import { CheckIcon, CopyIcon, ExternalLinkIcon, Loader2Icon, TriangleAlertIcon, type LucideIcon } from 'lucide-react'
import { Children, useId, useState, type ComponentProps, type ReactNode } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { toast } from 'sonner'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { humanize } from '@/utils/format'

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl leading-tight text-balance">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

/** Related figures in one container, split by 1px dividers. */
export function StatStrip({ children }: { children: ReactNode }) {
  const count = Children.count(children)
  return (
    // The gap shows the border colour behind it, so dividers stay right when the grid wraps.
    <div
      className={cn(
        'grid grid-cols-2 gap-px border bg-border',
        count === 5 ? 'lg:grid-cols-5' : 'lg:grid-cols-4',
        count % 2 === 1 && '[&>*:last-child]:max-lg:col-span-2',
      )}
    >
      {children}
    </div>
  )
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0 bg-card px-5 py-4">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="figure mt-1 text-[26px] leading-tight font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

const TONES: Record<string, string> = {
  good: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  warn: 'bg-amber-50 text-amber-800 ring-amber-200',
  bad: 'bg-red-50 text-red-700 ring-red-200',
  info: 'bg-sky-50 text-sky-700 ring-sky-200',
  idle: 'bg-zinc-100 text-zinc-700 ring-zinc-200',
}
const DOTS: Record<string, string> = {
  good: 'bg-emerald-500',
  warn: 'bg-amber-500',
  bad: 'bg-red-500',
  info: 'bg-sky-500',
  idle: 'bg-zinc-400',
}
const STATUS_TONE: Record<string, keyof typeof TONES> = {
  approved: 'good', validated: 'good', published: 'good', link_detected: 'good', completed: 'good', passed: 'good',
  supported: 'good', answered: 'good', partly_answered: 'warn', missing: 'bad', detected: 'good', success: 'good', high: 'good', ready_to_publish: 'info', generated: 'info',
  running: 'info', queued: 'info', selected: 'info', common_knowledge: 'idle', awaiting_approval: 'warn',
  awaiting_final_review: 'warn', pending_approval: 'warn', needs_review: 'warn', insufficient: 'warn',
  link_not_found: 'warn', inaccessible: 'warn', rate_limited: 'warn', outdated: 'warn', waiting: 'warn', low: 'warn',
  not_found: 'warn', failed: 'bad', rejected: 'bad', removed: 'bad', platform_rejected: 'bad', unsupported: 'bad',
  conflicting: 'bad', quota_exhausted: 'bad', config_error: 'bad', invalid_output: 'bad', transient_error: 'warn',
}

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const tone = STATUS_TONE[status] ?? 'idle'
  return (
    <span
      className={cn(
        'inline-flex h-5 shrink-0 items-center gap-1.5 px-2 text-xs font-medium whitespace-nowrap ring-1 ring-inset',
        TONES[tone],
      )}
    >
      <span className={cn('size-1.5', DOTS[tone])} aria-hidden />
      {label ?? humanize(status)}
    </span>
  )
}

export function Empty({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed px-6 py-12 text-center">
      <Icon className="size-6 text-muted-foreground" aria-hidden />
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
    </div>
  )
}

interface QueryLike {
  isPending: boolean
  isError: boolean
  error: Error | null
  refetch: () => unknown
}

/** Loading and error states for a query. Renders children once data is ready. */
export function QueryState({ query, children, rows = 4 }: { query: QueryLike; children: ReactNode; rows?: number }) {
  if (query.isPending) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading">
        {Array.from({ length: rows }, (_, i) => (
          <Skeleton key={i} className="h-14 w-full" />
        ))}
      </div>
    )
  }
  if (query.isError) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border p-4 text-sm">
        <TriangleAlertIcon className="size-4 text-destructive" aria-hidden />
        <span className="flex-1">{query.error?.message}</span>
        <Button variant="outline" size="sm" onClick={() => query.refetch()}>
          Try again
        </Button>
      </div>
    )
  }
  return children
}

export function Notice({ tone = 'warn', title, children }: { tone?: 'warn' | 'bad' | 'info'; title?: string; children: ReactNode }) {
  return (
    <div className={cn('px-3 py-2.5 text-sm ring-1 ring-inset', TONES[tone])} role={tone === 'bad' ? 'alert' : undefined}>
      {title && <p className="font-medium">{title}</p>}
      {children}
    </div>
  )
}

export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label: string
  hint?: ReactNode
  error?: string
  children: (props: { id: string; 'aria-invalid'?: boolean; 'aria-describedby'?: string }) => ReactNode
  className?: string
}) {
  const id = useId()
  const note = error ?? hint
  return (
    <div className={cn('space-y-1.5', className)}>
      <Label htmlFor={id}>{label}</Label>
      {children({ id, 'aria-invalid': error ? true : undefined, 'aria-describedby': note ? `${id}-note` : undefined })}
      {note && (
        <p id={`${id}-note`} className={cn('text-xs', error ? 'text-destructive' : 'text-muted-foreground')}>
          {note}
        </p>
      )}
    </div>
  )
}

/** A button that shows progress and blocks repeat clicks. */
export function BusyButton({ busy, children, disabled, ...props }: ComponentProps<typeof Button> & { busy?: boolean }) {
  return (
    <Button {...props} disabled={disabled || busy} aria-busy={busy}>
      {busy && <Loader2Icon className="animate-spin" aria-hidden />}
      {children}
    </Button>
  )
}

export function CopyButton({ text, label = 'Copy', ...props }: { text: string; label?: string } & ComponentProps<typeof Button>) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      toast.error('Copying was blocked by the browser. Select the text and copy it manually.')
    }
  }
  return (
    <Button type="button" variant="outline" size="sm" onClick={copy} disabled={!text} {...props}>
      {copied ? <CheckIcon aria-hidden /> : <CopyIcon aria-hidden />}
      {copied ? 'Copied' : label}
    </Button>
  )
}

export function ConfirmButton({
  title,
  description,
  confirm,
  onConfirm,
  children,
  ...props
}: { title: string; description: string; confirm: string; onConfirm: () => void } & ComponentProps<typeof Button>) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button {...props}>{children}</Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep</AlertDialogCancel>
          <AlertDialogAction onClick={onConfirm}>{confirm}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** Only web links render as links, and raw HTML is never rendered. */
export function Prose({ children }: { children: string }) {
  return (
    <div className="prose prose-sm max-w-none break-words">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{ a: ({ href, children: text }) => (href ? <SafeLink href={href}>{text}</SafeLink> : <span>{text}</span>) }}
      >
        {children}
      </Markdown>
    </div>
  )
}

export function SafeLink({ href, children, icon }: { href: string; children?: ReactNode; icon?: boolean }) {
  if (!/^https?:\/\//i.test(href)) return <span>{children ?? href}</span>
  return (
    <a href={href} target="_blank" rel="noreferrer" className="break-all underline underline-offset-2 hover:text-foreground">
      {children ?? href}
      {icon && <ExternalLinkIcon className="ml-1 inline size-3" aria-hidden />}
    </a>
  )
}

export function MarkdownEditor({
  value,
  onChange,
  label,
  readOnly,
  rows = 24,
}: {
  value: string
  onChange: (value: string) => void
  label: string
  readOnly?: boolean
  rows?: number
}) {
  return (
    <Tabs defaultValue={readOnly ? 'preview' : 'edit'}>
      <TabsList>
        <TabsTrigger value="edit">{readOnly ? 'Markdown' : 'Edit'}</TabsTrigger>
        <TabsTrigger value="preview">Preview</TabsTrigger>
      </TabsList>
      <TabsContent value="edit">
        <Textarea
          aria-label={label}
          value={value}
          readOnly={readOnly}
          onChange={(event) => onChange(event.target.value)}
          rows={rows}
          className="field-sizing-fixed font-mono text-[13px] leading-relaxed"
        />
      </TabsContent>
      <TabsContent value="preview">
        <div className="min-h-40 rounded-lg border p-5">
          <Prose>{value || '*Nothing to preview yet.*'}</Prose>
        </div>
      </TabsContent>
    </Tabs>
  )
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size))
  if (pages === 1) return null
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center justify-end gap-3 text-sm">
      <span className="text-muted-foreground">
        Page {page} of {pages}
      </span>
      <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </Button>
      <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </Button>
    </nav>
  )
}

export function Choice({
  value,
  onChange,
  options,
  placeholder,
  id,
  label,
  className,
}: {
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
  placeholder?: string
  id?: string
  label?: string
  className?: string
}) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger id={id} aria-label={label} className={cn('max-w-full', className)}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
