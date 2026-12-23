import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { BrandMark } from '@/components/Brand'
import { BusyButton, Field, Notice } from '@/components/common'
import { ThemeToggle } from '@/components/ThemeToggle'
import { Input } from '@/components/ui/input'
import { useAuth } from '@/context/auth'
import { api } from '@/services/api'

const loginSchema = z.object({
  full_name: z.string().max(200),
  email: z.email('Enter a valid email address.'),
  password: z.string().min(1, 'Enter your password.'),
})
const registerSchema = loginSchema.extend({
  password: z.string().min(10, 'Use at least 10 characters.').max(200),
})
type Form = z.infer<typeof loginSchema>

export function SignIn() {
  const { signIn } = useAuth()
  const [failure, setFailure] = useState('')
  const { data } = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api.get<{ registration_open: boolean }>('/auth/status'),
  })
  const [chosen, setChosen] = useState<'login' | 'register' | null>(null)
  // A new installation has no accounts, so start with registration.
  const mode = data?.registration_open ? (chosen ?? 'register') : 'login'
  const form = useForm<Form>({
    resolver: zodResolver(mode === 'register' ? registerSchema : loginSchema),
    defaultValues: { full_name: '', email: '', password: '' },
  })
  const { errors, isSubmitting } = form.formState

  const submit = form.handleSubmit(async (values) => {
    setFailure('')
    try {
      await signIn(mode, values)
    } catch (error) {
      setFailure((error as Error).message)
    }
  })

  return (
    <div className="grid min-h-svh bg-frame lg:grid-cols-[1.1fr_1fr]">
      {/* Stays petrol in both modes. */}
      <aside className="hidden flex-col justify-between bg-[#103f57] p-10 text-white lg:flex xl:p-14">
        <div className="flex items-center gap-2.5">
          <BrandMark className="size-8 [&_path:last-child]:fill-[#fac212]" />
          <p className="font-heading text-lg font-bold">Blog Platform</p>
        </div>
        <div className="max-w-lg space-y-5">
          <p className="font-heading text-4xl leading-[1.1] font-bold">From topic to a sourced blog, in one place.</p>
          <p className="max-w-md text-white/80">
            Research a topic, write from checked sources, adapt the result for each platform and track your backlinks.
          </p>
        </div>
        <p className="text-sm text-white/70">You approve every article and publish it yourself.</p>
      </aside>
      <main className="relative flex items-center justify-center px-4 py-16">
        <div className="absolute top-3 right-3">
          <ThemeToggle />
        </div>
        <form onSubmit={submit} noValidate className="w-full max-w-md space-y-4 border bg-card p-6 sm:p-8">
          <BrandMark className="lg:hidden" />
          <div>
            <h1 className="text-2xl">{mode === 'register' ? 'Create your account' : 'Sign in'}</h1>
            {mode === 'register' && (
              <p className="mt-1 text-sm text-muted-foreground">The first account becomes the administrator.</p>
            )}
          </div>
          {failure && <Notice tone="bad">{failure}</Notice>}
          {mode === 'register' && (
            <Field label="Full name">{(props) => <Input {...props} autoComplete="name" {...form.register('full_name')} />}</Field>
          )}
          <Field label="Email" error={errors.email?.message}>
            {(props) => <Input {...props} type="email" autoComplete="email" {...form.register('email')} />}
          </Field>
          <Field
            label="Password"
            error={errors.password?.message}
            hint={mode === 'register' ? 'At least 10 characters.' : undefined}
          >
            {(props) => (
              <Input
                {...props}
                type="password"
                autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                {...form.register('password')}
              />
            )}
          </Field>
          <BusyButton type="submit" size="lg" className="w-full" busy={isSubmitting}>
            {mode === 'register' ? 'Create account' : 'Sign in'}
          </BusyButton>
          {data?.registration_open && (
            <button
              type="button"
              className="w-full text-center text-sm text-muted-foreground underline-offset-4 hover:underline"
              onClick={() => setChosen(mode === 'register' ? 'login' : 'register')}
            >
              {mode === 'register' ? 'I already have an account' : 'Create an account'}
            </button>
          )}
        </form>
      </main>
    </div>
  )
}
