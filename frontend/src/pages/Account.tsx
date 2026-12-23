import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery } from '@tanstack/react-query'
import { useTheme } from 'next-themes'
import { useEffect, useState, type ReactNode } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { BusyButton, Choice, Field, PageHeader, Pager, QueryState } from '@/components/common'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/context/auth'
import { useAction, usePreferences } from '@/hooks/queries'
import { api } from '@/services/api'
import type { AuditEntry, Page, Preferences, User } from '@/types'
import { formatDateTime } from '@/utils/format'

const ROLES = [
  { value: 'admin', label: 'Administrator' },
  { value: 'editor', label: 'Editor' },
  { value: 'viewer', label: 'Viewer' },
]
const password = z.string().min(10, 'Use at least 10 characters.').max(200)

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="max-w-xl space-y-4 rounded-xl border p-5">
      <h2>{title}</h2>
      {children}
    </section>
  )
}

function Profile() {
  const { user, setUser } = useAuth()
  const [name, setName] = useState(user?.full_name ?? '')
  const save = useAction(() => api.put<User>('/users/me', { full_name: name }), { success: 'Profile saved', onSuccess: setUser })
  return (
    <Section title="Profile">
      <Field label="Email">{(props) => <Input {...props} value={user?.email ?? ''} readOnly />}</Field>
      <Field label="Full name">
        {(props) => <Input {...props} maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />}
      </Field>
      <BusyButton busy={save.isPending} disabled={name === user?.full_name} onClick={() => save.mutate()}>
        Save profile
      </BusyButton>
    </Section>
  )
}

function PreferencesForm({ data }: { data: Preferences }) {
  const { theme, setTheme } = useTheme()
  const form = useForm<Preferences>({ defaultValues: data })
  const { setValue } = form
  // Show the mode in use, so saving other preferences never undoes the switch in the top bar.
  useEffect(() => {
    if (theme) setValue('theme', theme as Preferences['theme'])
  }, [theme, setValue])
  const save = useAction((values: Preferences) => api.put<Preferences>('/users/me/preferences', values), {
    invalidate: [['preferences']],
    success: 'Preferences saved',
    onSuccess: (saved) => setTheme(saved.theme),
  })
  return (
    <Section title="Writing defaults and theme">
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
        <Field label="Default tone">{(props) => <Input {...props} maxLength={100} {...form.register('default_tone')} />}</Field>
        <Field label="Default audience">
          {(props) => <Input {...props} maxLength={300} {...form.register('default_audience')} />}
        </Field>
        <Field label="Default language">
          {(props) => <Input {...props} required minLength={2} maxLength={50} {...form.register('default_language')} />}
        </Field>
        <Field label="Theme">
          {(props) => (
            <Choice
              id={props.id}
              value={form.watch('theme')}
              onChange={(value) => form.setValue('theme', value as Preferences['theme'])}
              options={[
                { value: 'system', label: 'Match my device' },
                { value: 'light', label: 'White' },
                { value: 'dark', label: 'Black' },
              ]}
            />
          )}
        </Field>
        <BusyButton type="submit" busy={save.isPending}>
          Save preferences
        </BusyButton>
      </form>
    </Section>
  )
}

const passwordSchema = z.object({ current_password: z.string().min(1, 'Enter your current password.'), new_password: password })

function PasswordForm() {
  const { signOut } = useAuth()
  const form = useForm({ resolver: zodResolver(passwordSchema), defaultValues: { current_password: '', new_password: '' } })
  const change = useAction((values: z.infer<typeof passwordSchema>) => api.post('/users/me/password', values), {
    success: 'Password changed. Sign in again.',
    onSuccess: () => void signOut(),
  })
  const { errors } = form.formState
  return (
    <Section title="Password">
      <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => change.mutate(values))}>
        <Field label="Current password" error={errors.current_password?.message}>
          {(props) => <Input {...props} type="password" autoComplete="current-password" {...form.register('current_password')} />}
        </Field>
        <Field label="New password" error={errors.new_password?.message} hint="At least 10 characters. Every session is signed out.">
          {(props) => <Input {...props} type="password" autoComplete="new-password" {...form.register('new_password')} />}
        </Field>
        <BusyButton type="submit" busy={change.isPending}>
          Change password
        </BusyButton>
      </form>
    </Section>
  )
}

const userSchema = z.object({ email: z.email('Enter a valid email address.'), full_name: z.string().max(200), password })

function Users() {
  const { user: me } = useAuth()
  const [role, setRole] = useState('editor')
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.get<User[]>('/users') })
  const form = useForm({ resolver: zodResolver(userSchema), defaultValues: { email: '', full_name: '', password: '' } })
  const create = useAction((values: z.infer<typeof userSchema>) => api.post('/users', { ...values, role }), {
    invalidate: [['users'], ['audit']],
    success: 'User added',
    onSuccess: () => form.reset(),
  })
  const update = useAction(({ id, ...body }: { id: string; role?: string; is_active?: boolean }) => api.patch(`/users/${id}`, body), {
    invalidate: [['users'], ['audit']],
  })
  const { errors } = form.formState
  return (
    <div className="space-y-6">
      <QueryState query={users}>
        <ul className="divide-y rounded-xl border text-sm">
          {users.data?.map((user) => (
            <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="min-w-0">
                <p className="font-medium">{user.full_name || user.email}</p>
                <p className="text-muted-foreground">{user.email}</p>
              </div>
              {user.id === me?.id ? (
                <span className="text-muted-foreground">You</span>
              ) : (
                <div className="flex items-center gap-4">
                  <Choice
                    label={`Role for ${user.email}`}
                    value={user.role}
                    onChange={(value) => update.mutate({ id: user.id, role: value })}
                    options={ROLES}
                  />
                  <label className="flex items-center gap-2">
                    <Switch checked={user.is_active} onCheckedChange={(value) => update.mutate({ id: user.id, is_active: value })} />
                    Active
                  </label>
                </div>
              )}
            </li>
          ))}
        </ul>
      </QueryState>
      <Section title="Add a user">
        <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => create.mutate(values))}>
          <Field label="Email" error={errors.email?.message}>
            {(props) => <Input {...props} type="email" autoComplete="off" {...form.register('email')} />}
          </Field>
          <Field label="Full name">{(props) => <Input {...props} autoComplete="off" {...form.register('full_name')} />}</Field>
          <Field label="Temporary password" error={errors.password?.message} hint="Share it privately and ask them to change it.">
            {(props) => <Input {...props} type="password" autoComplete="new-password" {...form.register('password')} />}
          </Field>
          <Field label="Role" hint="Editors create and publish. Viewers can only read.">
            {(props) => <Choice id={props.id} value={role} onChange={setRole} options={ROLES} />}
          </Field>
          <BusyButton type="submit" busy={create.isPending}>
            Add user
          </BusyButton>
        </form>
      </Section>
    </div>
  )
}

function AuditLog() {
  const [page, setPage] = useState(1)
  const log = useQuery({ queryKey: ['audit', page], queryFn: () => api.get<Page<AuditEntry>>(`/users/audit-log?page=${page}`) })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.get<User[]>('/users') })
  return (
    <QueryState query={log}>
      <ul className="divide-y rounded-xl border text-sm">
        {log.data?.items.map((entry) => (
          <li key={entry.id} className="flex flex-wrap justify-between gap-3 px-4 py-2.5">
            <span>
              <code className="text-xs">{entry.action}</code>{' '}
              <span className="text-muted-foreground">
                {users.data?.find((user) => user.id === entry.user_id)?.email ?? 'Unknown user'}
              </span>
            </span>
            <time className="text-muted-foreground">{formatDateTime(entry.created_at)}</time>
          </li>
        ))}
      </ul>
      {log.data && <Pager {...log.data} onPage={setPage} />}
    </QueryState>
  )
}

export default function Account() {
  const { isAdmin } = useAuth()
  const preferences = usePreferences()
  return (
    <>
      <PageHeader title="Users & Account" />
      <Tabs defaultValue="account">
        {isAdmin && (
          <TabsList>
            <TabsTrigger value="account">My account</TabsTrigger>
            <TabsTrigger value="users">Users</TabsTrigger>
            <TabsTrigger value="audit">Audit log</TabsTrigger>
          </TabsList>
        )}
        <TabsContent value="account" className="space-y-5 pt-4">
          <Profile />
          <QueryState query={preferences}>{preferences.data && <PreferencesForm data={preferences.data} />}</QueryState>
          <PasswordForm />
        </TabsContent>
        {isAdmin && (
          <>
            <TabsContent value="users" className="pt-4">
              <Users />
            </TabsContent>
            <TabsContent value="audit" className="pt-4">
              <AuditLog />
            </TabsContent>
          </>
        )}
      </Tabs>
    </>
  )
}
