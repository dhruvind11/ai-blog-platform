import { PlusIcon, Trash2Icon } from 'lucide-react'
import { useFieldArray, useForm, type FieldPath } from 'react-hook-form'
import { BusyButton, Choice, Field, Notice, PageHeader, QueryState, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { useAuth } from '@/context/auth'
import { useAction, usePlatforms, useSettings } from '@/hooks/queries'
import { api } from '@/services/api'
import type { AutomationConfig, Platform, SettingsInfo } from '@/types'

const PROVIDERS = [
  { value: 'gemini', label: 'Google Gemini' },
  { value: 'grok', label: 'xAI Grok' },
]

type NumberKey = {
  [K in keyof AutomationConfig]: AutomationConfig[K] extends number ? K : never
}[keyof AutomationConfig]

interface NumberSetting {
  name: NumberKey
  label: string
  min: number
  max?: number
  hint?: string
}

const LIMITS: NumberSetting[] = [
  { name: 'daily_request_limit', label: 'Daily request limit', min: 0, hint: '0 means no limit.' },
  { name: 'daily_token_limit', label: 'Daily token limit', min: 0, hint: '0 means no limit.' },
  { name: 'max_output_tokens_light', label: 'Output tokens, light tasks', min: 256, max: 32000 },
  { name: 'max_output_tokens_heavy', label: 'Output tokens, long writing', min: 1024, max: 64000 },
  { name: 'max_retries', label: 'Retries per request', min: 0, max: 5 },
  { name: 'timeout_seconds', label: 'Request timeout (seconds)', min: 10, max: 300 },
  { name: 'response_cache_hours', label: 'AI response cache (hours)', min: 0, max: 720, hint: 'Identical requests reuse the saved answer.' },
]
const RESEARCH: NumberSetting[] = [
  { name: 'research_cache_days', label: 'Research cache (days)', min: 0, max: 90, hint: 'Time-sensitive facts expire after one day at most.' },
  { name: 'max_sources', label: 'Sources to read', min: 1, max: 10 },
  { name: 'min_sources', label: 'Minimum sources', min: 1, max: 10 },
  { name: 'min_facts', label: 'Minimum verified facts', min: 1, max: 20 },
  { name: 'max_research_attempts', label: 'Research attempts', min: 1, max: 4 },
  { name: 'max_fact_corrections', label: 'Automatic fact corrections', min: 0, max: 3 },
]

function ConfigForm({ info }: { info: SettingsInfo }) {
  const { isAdmin } = useAuth()
  const form = useForm<AutomationConfig>({ defaultValues: info.config })
  const pages = useFieldArray({ control: form.control, name: 'site_pages' })
  const save = useAction(
    (values: AutomationConfig) => api.put<SettingsInfo>('/settings', { ...values, website_url: values.website_url || null }),
    { invalidate: [['settings'], ['usage']], success: 'Settings saved', onSuccess: (saved) => form.reset(saved.config) },
  )
  const { errors, isDirty } = form.formState
  const fallback = form.watch('fallback_enabled')
  const secondary = form.watch('secondary_provider')

  const text = (name: FieldPath<AutomationConfig>, label: string) => (
    <Field key={name} label={label}>
      {(props) => <Input {...props} required {...form.register(name)} />}
    </Field>
  )
  const numbers = (settings: NumberSetting[]) => (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {settings.map(({ name, label, min, max, hint }) => (
        <Field key={name} label={label} hint={hint} error={errors[name]?.message}>
          {(props) => (
            <Input
              {...props}
              type="number"
              {...form.register(name, {
                valueAsNumber: true,
                validate: (value) =>
                  (Number.isInteger(value) && value >= min && (max === undefined || value <= max)) ||
                  (max === undefined ? `Enter ${min} or more.` : `Enter ${min} to ${max}.`),
              })}
            />
          )}
        </Field>
      ))}
    </div>
  )
  const provider = (name: 'primary_provider' | 'secondary_provider', label: string) => (
    <Field label={label}>
      {(props) => (
        <Choice
          id={props.id}
          className="w-full"
          value={form.watch(name)}
          onChange={(value) => form.setValue(name, value as AutomationConfig[typeof name], { shouldDirty: true })}
          options={PROVIDERS}
        />
      )}
    </Field>
  )
  return (
    <form onSubmit={form.handleSubmit((values) => save.mutate(values))} noValidate>
      <fieldset disabled={!isAdmin} className="space-y-9">
        <section className="space-y-4">
          <h2>Providers</h2>
          <ul className="divide-y rounded-xl border text-sm">
            {info.providers.map((item) => (
              <li key={item.name} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <span className="min-w-0 flex-1 basis-64">
                  <span className="font-medium">{PROVIDERS.find((p) => p.value === item.name)?.label}</span>
                  <span className="block text-muted-foreground">{item.free_tier_note}</span>
                </span>
                <StatusBadge status={item.configured ? 'approved' : 'pending'} label={item.configured ? 'Key set' : 'No key'} />
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">API keys are set in the backend environment and are never shown here.</p>
          <div className="grid gap-5 sm:grid-cols-2">
            {provider('primary_provider', 'Primary provider')}
            {provider('secondary_provider', 'Fallback provider')}
            {text('gemini_models.light', 'Gemini model, light tasks')}
            {text('gemini_models.heavy', 'Gemini model, long writing')}
            {text('grok_models.light', 'Grok model, light tasks')}
            {text('grok_models.heavy', 'Grok model, long writing')}
          </div>
          <label className="flex items-center gap-3 text-sm">
            <Switch
              checked={fallback}
              onCheckedChange={(value) => form.setValue('fallback_enabled', value, { shouldDirty: true })}
            />
            Use the fallback provider when the primary fails or runs out of quota
          </label>
          {fallback && secondary === 'grok' && (
            <Notice>xAI lists no free API tier, so each fallback request to Grok is normally billed to your account.</Notice>
          )}
        </section>
        <section className="space-y-4">
          <h2>Usage limits</h2>
          {numbers(LIMITS)}
        </section>
        <section className="space-y-4">
          <h2>Research and fact checking</h2>
          {numbers(RESEARCH)}
        </section>
        <section className="space-y-4">
          <div>
            <h2>Your website</h2>
            <p className="text-sm text-muted-foreground">
              The AI can only suggest links to pages you list here. Nothing is sent to your website or its CMS.
            </p>
          </div>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Website name">{(props) => <Input {...props} {...form.register('website_name')} />}</Field>
            <Field label="Website address">
              {(props) => <Input {...props} type="url" placeholder="https://" {...form.register('website_url')} />}
            </Field>
          </div>
          {pages.fields.map((page, index) => (
            <div key={page.id} className="grid items-end gap-3 rounded-lg border p-3 sm:grid-cols-[1fr_1.4fr_1.6fr_auto]">
              <Field label="Page title">{(props) => <Input {...props} required {...form.register(`site_pages.${index}.title`)} />}</Field>
              <Field label="URL">
                {(props) => <Input {...props} type="url" placeholder="https://" {...form.register(`site_pages.${index}.url`)} />}
              </Field>
              <Field label="What it covers">{(props) => <Input {...props} {...form.register(`site_pages.${index}.description`)} />}</Field>
              <Button type="button" variant="ghost" size="icon" aria-label="Remove page" onClick={() => pages.remove(index)}>
                <Trash2Icon />
              </Button>
            </div>
          ))}
          <Button type="button" variant="outline" onClick={() => pages.append({ title: '', url: '', description: '' })}>
            <PlusIcon /> Add page
          </Button>
        </section>
        {isAdmin && (
          <div className="sticky bottom-0 border-t bg-background py-3">
            <BusyButton type="submit" busy={save.isPending} disabled={!isDirty}>
              Save settings
            </BusyButton>
          </div>
        )}
      </fieldset>
    </form>
  )
}

function PlatformCard({ platform }: { platform: Platform }) {
  const { isAdmin } = useAuth()
  const form = useForm({
    defaultValues: {
      min_words: platform.min_words,
      max_words: platform.max_words,
      audience: platform.audience,
      structure: platform.structure,
      link_guidance: platform.link_guidance,
      publishing_instructions: platform.publishing_instructions.join('\n'),
      compliance_warnings: platform.compliance_warnings.join('\n'),
    },
  })
  const lines = (value: string) => value.split('\n').map((line) => line.trim()).filter(Boolean)
  const invalidate = [['platforms'], ['platform-content']]
  const toggle = useAction((is_enabled: boolean) => api.put(`/platforms/${platform.id}`, { is_enabled }), { invalidate })
  const save = useAction((values: object) => api.put(`/platforms/${platform.id}`, values), {
    invalidate,
    success: `${platform.name} saved`,
    onSuccess: () => form.reset(form.getValues()),
  })
  return (
    <li className="rounded-xl border p-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="font-medium">{platform.name}</p>
          <p className="text-sm text-muted-foreground">
            {platform.category}, {platform.min_words} to {platform.max_words} words
          </p>
        </div>
        <Switch
          aria-label={`Enable ${platform.name}`}
          checked={platform.is_enabled}
          disabled={!isAdmin || platform.is_primary || toggle.isPending}
          onCheckedChange={(value) => toggle.mutate(value)}
        />
      </div>
      {isAdmin && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-muted-foreground">Edit guidance</summary>
          <form
            className="mt-3 space-y-4"
            onSubmit={form.handleSubmit((values) =>
              save.mutate({
                ...values,
                publishing_instructions: lines(values.publishing_instructions),
                compliance_warnings: lines(values.compliance_warnings),
              }),
            )}
          >
            <div className="grid gap-4 sm:grid-cols-[7rem_7rem_1fr]">
              <Field label="Min words">
                {(props) => <Input {...props} type="number" {...form.register('min_words', { valueAsNumber: true })} />}
              </Field>
              <Field label="Max words">
                {(props) => <Input {...props} type="number" {...form.register('max_words', { valueAsNumber: true })} />}
              </Field>
              <Field label="Audience">{(props) => <Input {...props} {...form.register('audience')} />}</Field>
            </div>
            <Field label="Content structure">{(props) => <Textarea {...props} rows={2} {...form.register('structure')} />}</Field>
            <Field label="Link placement">{(props) => <Textarea {...props} rows={2} {...form.register('link_guidance')} />}</Field>
            <Field label="Publishing steps" hint="One per line.">
              {(props) => <Textarea {...props} rows={4} {...form.register('publishing_instructions')} />}
            </Field>
            <Field label="Rules and warnings" hint="One per line.">
              {(props) => <Textarea {...props} rows={3} {...form.register('compliance_warnings')} />}
            </Field>
            <BusyButton type="submit" variant="outline" busy={save.isPending}>
              Save guidance
            </BusyButton>
          </form>
        </details>
      )}
    </li>
  )
}

export default function AiSettings() {
  const { isAdmin } = useAuth()
  const settings = useSettings()
  const platforms = usePlatforms()
  return (
    <>
      <PageHeader title="AI Settings" description={isAdmin ? undefined : 'Only administrators can change these settings.'} />
      <Tabs defaultValue="ai">
        <TabsList>
          <TabsTrigger value="ai">AI and research</TabsTrigger>
          <TabsTrigger value="platforms">Publishing platforms</TabsTrigger>
        </TabsList>
        <TabsContent value="ai" className="pt-4">
          <QueryState query={settings}>{settings.data && <ConfigForm info={settings.data} />}</QueryState>
        </TabsContent>
        <TabsContent value="platforms" className="pt-4">
          <QueryState query={platforms}>
            <ul className="space-y-3">
              {platforms.data?.map((platform) => (
                <PlatformCard key={platform.id} platform={platform} />
              ))}
            </ul>
          </QueryState>
        </TabsContent>
      </Tabs>
    </>
  )
}
