import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, query } from '@/services/api'
import type {
  Article,
  ArticleSummary,
  Page,
  Platform,
  PlatformContent,
  Preferences,
  SettingsInfo,
  Workflow,
  WorkflowDetail,
  WorkflowStatus,
} from '@/types'

const BUSY: WorkflowStatus[] = ['queued', 'running']
export const isBusy = (status?: WorkflowStatus) => !!status && BUSY.includes(status)

export const useArticles = (params: { status?: string; q?: string; page?: number; size?: number } = {}) =>
  useQuery({
    queryKey: ['articles', params],
    queryFn: () => api.get<Page<ArticleSummary>>(`/blogs${query(params)}`),
    placeholderData: (previous) => previous,
  })

export const useArticle = (id?: string | null) =>
  useQuery({ queryKey: ['article', id], queryFn: () => api.get<Article>(`/blogs/${id}`), enabled: !!id })

export const usePlatforms = () =>
  useQuery({ queryKey: ['platforms'], queryFn: () => api.get<Platform[]>('/platforms') })

export const usePlatformContent = (articleId?: string | null) =>
  useQuery({
    queryKey: ['platform-content', articleId],
    queryFn: () => api.get<PlatformContent[]>(`/blogs/${articleId}/platform-content`),
    enabled: !!articleId,
  })

export const useSettings = () =>
  useQuery({ queryKey: ['settings'], queryFn: () => api.get<SettingsInfo>('/settings') })

export const usePreferences = () =>
  useQuery({ queryKey: ['preferences'], queryFn: () => api.get<Preferences>('/users/me/preferences') })

export const useWorkflows = (size = 10) =>
  useQuery({
    queryKey: ['workflows', size],
    queryFn: () => api.get<Page<Workflow>>(`/workflows${query({ size })}`),
    refetchInterval: (q) => (q.state.data?.items.some((w) => isBusy(w.status)) ? 3000 : false),
  })

/** Polls only while a step is running. */
export const useWorkflow = (id?: string | null) =>
  useQuery({
    queryKey: ['workflow', id],
    queryFn: () => api.get<WorkflowDetail>(`/workflows/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (isBusy(q.state.data?.status) ? 2000 : false),
  })

interface ActionOptions<TData, TVars> {
  invalidate?: QueryKey[]
  success?: string
  onSuccess?: (data: TData, variables: TVars) => void
}

/** A mutation that reports errors, confirms success and refreshes related data. */
export function useAction<TData = unknown, TVars = void>(
  mutationFn: (variables: TVars) => Promise<TData>,
  { invalidate = [], success, onSuccess }: ActionOptions<TData, TVars> = {},
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: async (data, variables) => {
      if (success) toast.success(success)
      await Promise.all(invalidate.map((queryKey) => queryClient.invalidateQueries({ queryKey })))
      onSuccess?.(data, variables)
    },
    onError: (error) => toast.error(error.message),
  })
}
