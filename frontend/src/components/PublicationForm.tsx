import { useState } from 'react'
import { BusyButton, Field } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useAction } from '@/hooks/queries'
import { api } from '@/services/api'
import type { PlatformContent, PublicationStatus } from '@/types'

/** Local date for <input type="date">, not the UTC date. */
const toDateInput = (value: string | null) => {
  const date = value ? new Date(value) : new Date()
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}

/** Records what a person did on the platform. The app never publishes anything itself. */
export function PublicationForm({ content, onDone }: { content: PlatformContent; onDone?: () => void }) {
  const [url, setUrl] = useState(content.published_url ?? '')
  const [date, setDate] = useState(toDateInput(content.published_at))
  const [notes, setNotes] = useState(content.notes)
  const update = useAction(
    (status: PublicationStatus) =>
      api.post(`/platform-content/${content.id}/publication`, {
        status,
        notes,
        ...(status === 'published' && { published_url: url, published_at: new Date(`${date}T12:00:00`).toISOString() }),
      }),
    {
      success: 'Publishing status saved',
      invalidate: [['platform-content'], ['tracker'], ['backlinks'], ['overview'], ['analytics'], ['workflow'], ['article'], ['package']],
      onSuccess: onDone,
    },
  )
  const approved = content.generation_status === 'approved'
  const published = content.publication_status === 'published'
  const skipped = content.publication_status === 'skipped' || content.publication_status === 'rejected'
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        update.mutate('published')
      }}
    >
      <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
        <Field
          label="Published URL"
          hint={approved ? 'Paste the live address after you publish.' : 'Approve this content before recording a publication.'}
        >
          {(props) => (
            <Input
              {...props}
              type="url"
              required
              disabled={!approved}
              placeholder="https://"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
            />
          )}
        </Field>
        <Field label="Published on">
          {(props) => (
            <Input {...props} type="date" required disabled={!approved} value={date} onChange={(event) => setDate(event.target.value)} />
          )}
        </Field>
      </div>
      <Field label="Notes">
        {(props) => <Textarea {...props} rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} />}
      </Field>
      <div className="flex flex-wrap gap-2">
        <BusyButton type="submit" busy={update.isPending} disabled={!approved}>
          {published ? 'Update publication' : 'Mark as published'}
        </BusyButton>
        {approved && content.publication_status !== 'ready_to_publish' && (
          <Button type="button" variant="outline" disabled={update.isPending} onClick={() => update.mutate('ready_to_publish')}>
            Mark as ready
          </Button>
        )}
        {!published && !skipped && (
          <>
            <Button type="button" variant="ghost" disabled={update.isPending} onClick={() => update.mutate('skipped')}>
              Skip platform
            </Button>
            <Button type="button" variant="ghost" disabled={update.isPending} onClick={() => update.mutate('rejected')}>
              Rejected by platform
            </Button>
          </>
        )}
      </div>
    </form>
  )
}
