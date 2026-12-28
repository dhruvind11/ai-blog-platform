import { PlusIcon } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { BusyButton, Choice, ConfirmButton, Field, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useAuth } from '@/context/auth'
import { useAction } from '@/hooks/queries'
import { api } from '@/services/api'
import type { Provider, SettingsInfo } from '@/types'

/** Shortcuts that fill in the address. Any other OpenAI-compatible service works too. */
const SERVICES = [
  { value: 'https://openrouter.ai/api/v1', label: 'OpenRouter' },
  { value: 'https://api.anthropic.com/v1', label: 'Anthropic Claude' },
  { value: 'https://api.deepseek.com', label: 'DeepSeek' },
  { value: 'https://api.groq.com/openai/v1', label: 'Groq' },
  { value: 'https://api.mistral.ai/v1', label: 'Mistral' },
  { value: 'http://localhost:11434/v1', label: 'Ollama (this computer)' },
  { value: 'other', label: 'Another service' },
]

const KEY_STATUS = {
  saved: { status: 'approved', label: 'Key saved' },
  environment: { status: 'approved', label: 'Key from .env' },
  unreadable: { status: 'failed', label: 'Enter key again' },
  none: { status: 'pending', label: 'No key' },
}

interface ProviderValues {
  name: string
  base_url: string
  light_model: string
  heavy_model: string
  api_key: string
}

function ProviderForm({ provider, onDone }: { provider?: Provider; onDone: () => void }) {
  const [service, setService] = useState('')
  const form = useForm<ProviderValues>({
    defaultValues: {
      name: provider?.name ?? '',
      base_url: provider?.base_url ?? '',
      light_model: provider?.light_model ?? '',
      heavy_model: provider?.heavy_model ?? '',
      api_key: '',
    },
  })
  const { errors } = form.formState
  const save = useAction(
    (values: ProviderValues) => {
      if (!provider) return api.post<SettingsInfo>('/settings/providers', values)
      const { name, base_url, ...rest } = values
      return api.put<SettingsInfo>(`/settings/providers/${provider.slug}`, provider.is_builtin ? rest : { name, base_url, ...rest })
    },
    { invalidate: [['settings']], success: 'Provider saved', onSuccess: onDone },
  )
  const required = (message: string) => ({ validate: (value: string) => !!value.trim() || message })
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      {!provider && (
        <Field label="Service">
          {(props) => (
            <Choice
              id={props.id}
              className="w-full"
              placeholder="Choose a service"
              value={service}
              onChange={(value) => {
                setService(value)
                const known = SERVICES.find((s) => s.value === value && value !== 'other')
                form.setValue('name', known?.label ?? '', { shouldValidate: !!known })
                form.setValue('base_url', known?.value ?? '', { shouldValidate: !!known })
              }}
              options={SERVICES}
            />
          )}
        </Field>
      )}
      {!provider?.is_builtin && (
        <>
          <Field label="Name" error={errors.name?.message}>
            {(props) => <Input {...props} maxLength={60} {...form.register('name', required('Enter a name.'))} />}
          </Field>
          <Field
            label="API address"
            error={errors.base_url?.message}
            hint="The service's OpenAI-compatible base URL, which usually ends in /v1."
          >
            {(props) => (
              <Input
                {...props}
                type="url"
                placeholder="https://api.example.com/v1"
                {...form.register('base_url', required('Enter the API address.'))}
              />
            )}
          </Field>
        </>
      )}
      <Field
        label="API key"
        hint={
          provider?.key_source === 'saved'
            ? `Leave empty to keep the saved key${provider.key_hint ? ` ending in ${provider.key_hint}` : ''}.`
            : 'Encrypted before it is saved, and never shown again.'
        }
      >
        {(props) => <Input {...props} type="password" autoComplete="new-password" spellCheck={false} {...form.register('api_key')} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Model, light tasks" error={errors.light_model?.message} hint="Research, SEO and checks. A cheap model is enough.">
          {(props) => <Input {...props} maxLength={100} spellCheck={false} {...form.register('light_model', required('Enter a model name.'))} />}
        </Field>
        <Field label="Model, long writing" error={errors.heavy_model?.message} hint="Writes the articles. If one model is busy, the other steps in.">
          {(props) => <Input {...props} maxLength={100} spellCheck={false} {...form.register('heavy_model', required('Enter a model name.'))} />}
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onDone}>
          Cancel
        </Button>
        <BusyButton type="submit" busy={save.isPending}>
          {provider ? 'Save provider' : 'Add provider'}
        </BusyButton>
      </div>
    </form>
  )
}

function ProviderRow({ provider, inUse, onEdit }: { provider: Provider; inUse: boolean; onEdit: () => void }) {
  const { isAdmin } = useAuth()
  const path = `/settings/providers/${provider.slug}`
  const invalidate = [['settings']]
  const test = useAction(() => api.post<{ ok: boolean; message: string }>(`${path}/test`), {
    invalidate: [['usage']],
    onSuccess: ({ ok, message }) => (ok ? toast.success(message) : toast.error(`${provider.name}: ${message}`)),
  })
  const removeKey = useAction(() => api.delete(`${path}/key`), { invalidate, success: 'Key removed' })
  const remove = useAction(() => api.delete(path), { invalidate, success: `${provider.name} deleted` })
  const local = provider.configured && provider.key_source === 'none'
  const badge = local ? { status: 'approved', label: 'No key needed' } : KEY_STATUS[provider.key_source]
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 p-4">
      <div className="min-w-0 flex-1 basis-72">
        <p className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{provider.name}</span>
          <StatusBadge {...badge} />
        </p>
        <p className="mt-0.5 break-words text-muted-foreground">
          {provider.light_model === provider.heavy_model ? provider.light_model : `${provider.light_model} and ${provider.heavy_model}`}
        </p>
        <p className="text-xs break-words text-muted-foreground">{provider.note || provider.base_url}</p>
      </div>
      {isAdmin && (
        <div className="flex flex-wrap gap-2">
          {provider.configured && (
            <BusyButton size="sm" variant="outline" busy={test.isPending} onClick={() => test.mutate()}>
              Test
            </BusyButton>
          )}
          <Button size="sm" variant="outline" aria-label={`Edit ${provider.name}`} onClick={onEdit}>
            {provider.configured ? 'Edit' : 'Add key'}
          </Button>
          {(provider.key_source === 'saved' || provider.key_source === 'unreadable') && (
            <ConfirmButton
              size="sm"
              variant="ghost"
              title={`Remove the ${provider.name} key?`}
              description="The saved key is erased from this app. If the backend's .env file has a key for this provider, that one is used instead."
              confirm="Remove key"
              onConfirm={() => removeKey.mutate()}
            >
              Remove key
            </ConfirmButton>
          )}
          {!provider.is_builtin && !inUse && (
            <ConfirmButton
              size="sm"
              variant="ghost"
              title={`Delete ${provider.name}?`}
              description="The provider and its key are deleted. Past usage records are kept."
              confirm="Delete provider"
              onConfirm={() => remove.mutate()}
            >
              Delete
            </ConfirmButton>
          )}
        </div>
      )}
    </li>
  )
}

export function AiProviders({ info }: { info: SettingsInfo }) {
  const { isAdmin } = useAuth()
  const [editing, setEditing] = useState<Provider | 'new' | null>(null)
  const provider = editing === 'new' ? undefined : (editing ?? undefined)
  const used = [info.config.primary_provider, info.config.secondary_provider]
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2>Providers and API keys</h2>
          <p className="text-sm text-muted-foreground">Changes here apply straight away. Test sends one small request to each model.</p>
        </div>
        {isAdmin && (
          <Button variant="outline" onClick={() => setEditing('new')}>
            <PlusIcon /> Add provider
          </Button>
        )}
      </div>
      <ul className="divide-y rounded-xl border text-sm">
        {info.providers.map((item) => (
          <ProviderRow key={item.slug} provider={item} inUse={used.includes(item.slug)} onEdit={() => setEditing(item)} />
        ))}
      </ul>
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>{provider ? provider.name : 'Add provider'}</DialogTitle>
            <DialogDescription>
              {provider ? 'Set the API key and the models to use.' : 'Connect any service that offers an OpenAI-compatible API.'}
            </DialogDescription>
          </DialogHeader>
          <ProviderForm key={provider?.slug ?? 'new'} provider={provider} onDone={() => setEditing(null)} />
        </DialogContent>
      </Dialog>
    </section>
  )
}
