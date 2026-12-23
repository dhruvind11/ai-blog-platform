import { useQuery } from '@tanstack/react-query'
import { DownloadIcon, ImageIcon, SparklesIcon, UploadIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { ArticleBar, ArticleList } from '@/components/ArticleList'
import {
  BusyButton,
  ConfirmButton,
  CopyButton,
  Empty,
  Field,
  Notice,
  PageHeader,
  QueryState,
  StatusBadge,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { useAction } from '@/hooks/queries'
import { api, uploadFile } from '@/services/api'
import type { ImagePrompt, ImageUpload } from '@/types'
import { formatBytes, saveBlob } from '@/utils/format'

const MAX_MB = 10

/** Images need the auth header, so they load as blobs instead of plain src URLs. */
function Preview({ image, alt }: { image: ImageUpload; alt: string }) {
  const blob = useQuery({
    queryKey: ['image-file', image.id],
    queryFn: () => api.blob(`/images/${image.id}/file`),
    staleTime: Infinity,
  })
  const [src, setSrc] = useState('')
  useEffect(() => {
    if (!blob.data) return
    const url = URL.createObjectURL(blob.data)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [blob.data])
  if (blob.isError) return <Notice tone="bad">{blob.error.message}</Notice>
  return src ? (
    <img src={src} alt={alt} className="max-h-80 w-full rounded-lg border bg-muted object-contain" />
  ) : (
    <Skeleton className="h-52 w-full" />
  )
}

function PromptCard({ prompt }: { prompt: ImagePrompt }) {
  const { canEdit } = useAuth()
  const [text, setText] = useState(prompt.prompt)
  const [alt, setAlt] = useState(prompt.alt_text)
  const [progress, setProgress] = useState<number | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const image = prompt.uploads[0]
  const invalidate = [['image-prompts', prompt.article_id]]
  const dirty = text !== prompt.prompt || alt !== prompt.alt_text

  const save = useAction(() => api.put(`/images/prompts/${prompt.id}`, { prompt: text, alt_text: alt }), {
    invalidate,
    success: 'Prompt saved',
  })
  const upload = useAction(
    (file: File) => uploadFile<ImageUpload>('/images/upload', { prompt_id: prompt.id }, file, setProgress),
    { invalidate, success: 'Image uploaded' },
  )
  const review = useAction((status: string) => api.patch(`/images/${image.id}`, { status }), { invalidate })
  const remove = useAction(() => api.delete(`/images/${image.id}`), { invalidate, success: 'Image deleted' })

  const choose = (file?: File) => {
    if (!file) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      toast.error('Choose a JPG, PNG or WebP image.')
    } else if (file.size > MAX_MB * 1024 * 1024) {
      toast.error(`Images must be ${MAX_MB} MB or smaller. This one is ${formatBytes(file.size)}.`)
    } else {
      upload.mutate(file, { onSettled: () => setProgress(null) })
    }
  }
  const download = async () => {
    try {
      saveBlob(await api.blob(`/images/${image.id}/file`), image.original_name)
    } catch (error) {
      toast.error((error as Error).message)
    }
  }

  return (
    <li className="grid gap-6 rounded-xl border p-5 lg:grid-cols-2">
      <div className="space-y-4">
        <div>
          <h2>{prompt.kind === 'featured' ? 'Featured image' : 'In-article image'}</h2>
          <p className="text-sm text-muted-foreground">
            {prompt.placement}. {prompt.aspect_ratio}, {prompt.width} x {prompt.height}. {prompt.visual_style}
          </p>
        </div>
        <Field label="Prompt">
          {(props) => <Textarea {...props} rows={6} readOnly={!canEdit} value={text} onChange={(event) => setText(event.target.value)} />}
        </Field>
        <Field label="Alt text">
          {(props) => <Input {...props} readOnly={!canEdit} value={alt} onChange={(event) => setAlt(event.target.value)} />}
        </Field>
        <div className="flex flex-wrap gap-2">
          <CopyButton text={text} label="Copy prompt" size="default" />
          <CopyButton text={alt} label="Copy alt text" size="default" />
          {canEdit && (
            <BusyButton variant="outline" busy={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>
              Save
            </BusyButton>
          )}
        </div>
      </div>
      <div className="space-y-3">
        {image ? (
          <>
            <Preview image={image} alt={prompt.alt_text} />
            <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <StatusBadge status={image.status} />
              {image.width} x {image.height}, {formatBytes(image.size_bytes)}
            </div>
            {image.warnings.length > 0 && <Notice>{image.warnings.join(' ')}</Notice>}
          </>
        ) : (
          <div className="grid h-52 place-items-center rounded-lg border border-dashed px-6 text-center text-sm text-muted-foreground">
            Create the image in any AI image tool, then upload it here.
          </div>
        )}
        {progress !== null && (
          <div className="space-y-1">
            <Progress value={progress} aria-label="Upload progress" />
            <p className="text-xs text-muted-foreground">{progress < 100 ? `Uploading ${progress}%` : 'Checking the image'}</p>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {canEdit && (
            <>
              <input
                ref={input}
                type="file"
                className="hidden"
                accept="image/jpeg,image/png,image/webp"
                onChange={(event) => {
                  choose(event.target.files?.[0])
                  event.target.value = ''
                }}
              />
              <BusyButton variant={image ? 'outline' : 'default'} busy={upload.isPending} onClick={() => input.current?.click()}>
                <UploadIcon /> {image ? 'Replace' : 'Upload image'}
              </BusyButton>
            </>
          )}
          {image && (
            <>
              {canEdit && image.status !== 'approved' && (
                <Button disabled={review.isPending} onClick={() => review.mutate('approved')}>
                  Approve
                </Button>
              )}
              {canEdit && image.status !== 'rejected' && (
                <Button variant="outline" disabled={review.isPending} onClick={() => review.mutate('rejected')}>
                  Reject
                </Button>
              )}
              {image.status === 'approved' && (
                <Button variant="outline" onClick={download}>
                  <DownloadIcon /> Download
                </Button>
              )}
              {canEdit && (
                <ConfirmButton
                  variant="ghost"
                  title="Delete this image?"
                  description="The file is removed permanently. The prompt is kept."
                  confirm="Delete image"
                  onConfirm={() => remove.mutate()}
                >
                  Delete
                </ConfirmButton>
              )}
            </>
          )}
        </div>
      </div>
    </li>
  )
}

export default function ImageStudio() {
  const { canEdit } = useAuth()
  const [params] = useSearchParams()
  const id = params.get('article') ?? ''
  const prompts = useQuery({
    queryKey: ['image-prompts', id],
    queryFn: () => api.get<ImagePrompt[]>(`/images/prompts?article_id=${id}`),
    enabled: !!id,
  })
  const generate = useAction(() => api.post('/images/prompts/generate', { article_id: id }), {
    invalidate: [['image-prompts', id]],
    success: 'Prompts ready',
  })
  return (
    <>
      <PageHeader
        title="Image Prompt Studio"
        description="The AI writes prompts only. You create each image in a tool of your choice."
      />
      {id && <ArticleBar id={id} />}
      {!id ? (
        <ArticleList />
      ) : (
        <QueryState query={prompts}>
          {prompts.data?.length ? (
            <ul className="space-y-5">
              {prompts.data.map((prompt) => (
                <PromptCard key={prompt.id} prompt={prompt} />
              ))}
            </ul>
          ) : (
            <Empty icon={ImageIcon} title="No image prompts yet" />
          )}
          {canEdit && (
            <div className="mt-5 space-y-2">
              <BusyButton variant={prompts.data?.length ? 'outline' : 'default'} busy={generate.isPending} onClick={() => generate.mutate()}>
                <SparklesIcon /> {prompts.data?.length ? 'Generate new prompts' : 'Generate prompts'}
              </BusyButton>
              {!!prompts.data?.length && (
                <p className="text-xs text-muted-foreground">Prompts with an uploaded image are kept. The others are replaced.</p>
              )}
            </div>
          )}
        </QueryState>
      )}
    </>
  )
}
