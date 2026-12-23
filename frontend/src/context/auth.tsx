import { useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, onSessionExpired, refreshSession, setAccessToken } from '@/services/api'
import type { User } from '@/types'

interface AuthState {
  user: User | null
  loading: boolean
  canEdit: boolean
  isAdmin: boolean
  signIn: (mode: 'login' | 'register', body: { email: string; password: string; full_name?: string }) => Promise<void>
  signOut: () => Promise<void>
  setUser: (user: User) => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const queryClient = useQueryClient()

  useEffect(() => {
    onSessionExpired(() => setUser(null))
    refreshSession()
      .then(async (ok) => {
        if (ok) setUser(await api.get<User>('/auth/me'))
      })
      .catch(() => setUser(null))
      .finally(() => setLoading(false))
  }, [])

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      canEdit: user?.role === 'admin' || user?.role === 'editor',
      isAdmin: user?.role === 'admin',
      setUser,
      signIn: async (mode, body) => {
        const { access_token } = await api.post<{ access_token: string }>(`/auth/${mode}`, body)
        setAccessToken(access_token)
        setUser(await api.get<User>('/auth/me'))
      },
      signOut: async () => {
        await api.post('/auth/logout').catch(() => {})
        setAccessToken(null)
        setUser(null)
        queryClient.clear()
      },
    }),
    [user, loading, queryClient],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}

// eslint-disable-next-line react/only-export-components
export function useAuth(): AuthState {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
