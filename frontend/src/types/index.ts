export type Role = 'admin' | 'editor' | 'viewer'

export interface User {
  id: string
  email: string
  full_name: string
  role: Role
  is_active: boolean
  created_at: string
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

export interface Topic {
  id: string
  title: string
  summary: string
  category: string
  target_audience: string
  search_intent: string
  primary_keyword: string
  secondary_keywords: string[]
  questions: string[]
  source_urls: { title: string; url: string; publisher: string; date: string }[]
  status: 'suggested' | 'selected' | 'archived'
  created_at: string
  research_status: string | null
  article_id: string | null
}

export interface ResearchSummary {
  id: string
  topic_id: string | null
  query: string
  status: 'pending' | 'running' | 'validated' | 'insufficient' | 'failed'
  summary: string
  error: string
  retrieved_at: string | null
  expires_at: string | null
  created_at: string
}

export interface Research extends ResearchSummary {
  facts: { claim: string; quote: string; source_url: string; time_sensitive: boolean; credibility: string }[]
  assumptions: string[]
  conflicts: string[]
  outdated: string[]
  sources: {
    id: string
    url: string
    title: string
    publisher: string
    published_on: string | null
    retrieved_at: string
    credibility: string
    credibility_reason: string
  }[]
  from_cache: boolean
}

export interface SeoCheck {
  id: string
  label: string
  weight: number
  passed: boolean
  detail: string
}

export interface Claim {
  sentence: string
  verdict: string
  facts: string[]
  note: string
}

export interface ReaderQuestion {
  question: string
  verdict: 'answered' | 'partly_answered' | 'missing' | 'needs_review'
  quote: string
  facts: string[]
  note: string
}

export interface QualityCheck {
  id: string
  label: string
  status: 'passed' | 'needs_review' | 'not_checked'
  detail: string
  issues: { field: string; text: string; note: string; source_title: string; source_url: string }[]
}

export interface ArticleSummary {
  id: string
  title: string
  category: string
  status: 'draft' | 'pending_approval' | 'approved' | 'rejected'
  word_count: number
  primary_keyword: string
  created_at: string
  updated_at: string
}

export interface Article extends ArticleSummary {
  topic_id: string | null
  research_id: string | null
  content_markdown: string
  target_audience: string
  tone: string
  language: string
  target_words: number
  secondary_keywords: string[]
  seo_title: string
  meta_description: string
  slug: string
  written_by: string
  seo: {
    review?: { score: number; checks: SeoCheck[]; disclaimer: string }
    internal_links?: { title: string; url: string; anchor_text: string; reason: string }[]
    suggested_faqs?: string[]
    missing_elements?: string[]
    suggested_keywords?: string[]
    featured_image_alt?: string
    resource_opportunities?: string[]
  }
  fact_check: {
    status?: 'passed' | 'needs_review' | 'failed'
    counts?: Record<string, number>
    claims?: Claim[]
    note?: string
  }
  fact_check_stale: boolean
  quality: {
    status?: 'passed' | 'needs_review' | 'not_checked'
    problems?: number
    checks?: QualityCheck[]
    last_fix?: { changed: number; kept: boolean; message: string }
    questions?: { items: ReaderQuestion[]; from_title: boolean }
  }
  questions_stale: boolean
  faithfulness: { score: number; supported: number; total: number } | null
  sections: { key: string; heading: string }[]
  workflow_id: string | null
  website_url: string | null
}

export type WorkflowStatus =
  | 'queued'
  | 'running'
  | 'awaiting_approval'
  | 'awaiting_final_review'
  | 'ready_to_publish'
  | 'completed'
  | 'rejected'
  | 'failed'
  | 'cancelled'

export interface Workflow {
  id: string
  topic_id: string | null
  article_id: string | null
  status: WorkflowStatus
  current_node: string
  error: string
  created_at: string
  finished_at: string | null
  topic_title: string
}

export interface WorkflowDetail extends Workflow {
  steps: string[]
  logs: { id: string; node: string; status: string; message: string; duration_ms: number | null; created_at: string }[]
  approvals: { id: string; stage: string; decision: string; notes: string; created_at: string }[]
}

export interface Platform {
  id: string
  slug: string
  name: string
  url: string
  category: string
  content_format: string
  min_words: number
  max_words: number
  structure: string
  audience: string
  link_guidance: string
  publishing_instructions: string[]
  compliance_warnings: string[]
  is_primary: boolean
  is_enabled: boolean
}

export type PublicationStatus = 'not_ready' | 'ready_to_publish' | 'published' | 'rejected' | 'skipped'

export interface PlatformContent {
  id: string
  article_id: string
  article_title: string
  platform: Platform
  title: string
  subtitle: string
  body_markdown: string
  tags: string[]
  extras: {
    meta_description?: string
    image_suggestion?: string
    call_to_action?: string
    target_questions?: string[]
    communities?: { name: string; reason: string }[]
  }
  warnings: string[]
  skip_reason: string
  generation_status: 'pending' | 'generated' | 'approved' | 'skipped' | 'failed'
  publication_status: PublicationStatus
  published_url: string | null
  published_at: string | null
  notes: string
  updated_at: string
}

export interface Backlink {
  id: string
  article_id: string
  article_title: string
  platform_id: string
  platform_name: string
  target_website: string
  destination_url: string | null
  anchor_text: string
  link_context: string
  placement: string
  purpose: string
  risk_flags: string[]
  publication_url: string | null
  published_at: string | null
  status: string
  verification_status: string
  last_checked_at: string | null
  link_attribute: string
  detected_anchor: string
  notes: string
  created_at: string
}

export interface BacklinkDetail extends Backlink {
  verifications: {
    id: string
    method: string
    result: string
    http_status: number | null
    link_attribute: string
    raw_rel: string
    anchor_text: string
    detail: string
    created_at: string
  }[]
}

export interface ImageUpload {
  id: string
  prompt_id: string | null
  original_name: string
  mime_type: string
  size_bytes: number
  width: number
  height: number
  warnings: string[]
  status: 'pending' | 'approved' | 'rejected'
}

export interface ImagePrompt {
  id: string
  article_id: string
  kind: 'featured' | 'in_article'
  prompt: string
  placement: string
  visual_style: string
  aspect_ratio: string
  width: number
  height: number
  alt_text: string
  uploads: ImageUpload[]
}

export interface PackageLink {
  target_url: string | null
  anchor_text: string
  placement: string
}

export interface PlatformPackage {
  platform: string
  platform_slug: string
  platform_url: string
  title: string
  subtitle: string
  markdown: string
  html: string
  tags: string[]
  image_instructions: string
  links: PackageLink[]
  instructions: string[]
  warnings: string[]
  publication_status: PublicationStatus
}

export interface ContentPackage {
  article_id: string
  website: {
    title: string
    seo_title: string
    meta_description: string
    slug: string
    primary_keyword: string
    secondary_keywords: string[]
    markdown: string
    html: string
    internal_links: { title: string; url: string; anchor_text: string; reason: string }[]
    external_references: { title: string; url: string; publisher: string }[]
    images: { kind: string; prompt: string; alt_text: string; placement: string; dimensions: string }[]
  }
  platforms: PlatformPackage[]
}

export interface UsageTotals {
  requests: number
  cache_hits: number
  failed: number
  input_tokens: number | null
  output_tokens: number | null
  estimated_cost_usd: number | string | null
  tokens_unreported: number
  cost_unreported: number
  avg_latency_ms: number | string | null
}

export interface Overview {
  topics: number
  articles: number
  approved_articles: number
  pending_approvals: number
  active_workflows: number
  platform_content: number
  published_posts: number
  detected_backlinks: number
  usage: UsageTotals
  recent_activity: {
    id: string
    topic: string
    article_id: string | null
    workflow_id: string
    node: string
    status: string
    message: string
    created_at: string
  }[]
}

export interface BacklinkAnalytics {
  published_posts: number
  total: number
  live: number
  detected: number
  missing: number
  removed: number
  by_status: Record<string, number>
  by_platform: { name: string; count: number }[]
  by_target: { url: string; count: number }[]
  by_attribute: Record<string, number>
  timeline: { date: string; count: number }[]
  note: string
}

export interface PlatformAnalytics {
  name: string
  is_enabled: boolean
  generated: number
  ready: number
  published: number
  skipped: number
  rejected: number
}

interface UsageGroup {
  requests: number
  input_tokens: number | null
  output_tokens: number | null
  estimated_cost_usd: number | string | null
}

export interface UsageReport {
  days: number
  totals: UsageTotals
  today: UsageTotals
  limits: { requests: number; tokens: number }
  by_model: (UsageGroup & { provider: string; model: string })[]
  by_agent: (UsageGroup & { agent: string })[]
  by_day: (UsageGroup & { date: string })[]
  recent: {
    id: string
    provider: string
    model: string
    agent: string
    workflow_id: string | null
    input_tokens: number | null
    output_tokens: number | null
    estimated_cost_usd: number | string | null
    latency_ms: number
    retry_count: number
    status: string
    error: string
    created_at: string
  }[]
  cost_note: string
}

export interface Provider {
  slug: string
  name: string
  base_url: string
  light_model: string
  heavy_model: string
  is_builtin: boolean
  configured: boolean
  key_source: 'saved' | 'environment' | 'none' | 'unreadable'
  key_hint: string
  note: string
}

export interface AutomationConfig {
  primary_provider: string
  secondary_provider: string
  fallback_enabled: boolean
  max_output_tokens_light: number
  max_output_tokens_heavy: number
  max_retries: number
  timeout_seconds: number
  daily_request_limit: number
  daily_token_limit: number
  research_cache_days: number
  response_cache_hours: number
  max_sources: number
  min_sources: number
  min_facts: number
  max_research_attempts: number
  max_fact_corrections: number
  max_quality_fixes: number
  website_name: string
  website_url: string | null
  site_pages: { title: string; url: string; description: string }[]
}

export interface SettingsInfo {
  config: AutomationConfig
  providers: Provider[]
  web_search_configured: boolean
}

export interface Preferences {
  theme: 'light' | 'dark' | 'system'
  default_tone: string
  default_audience: string
  default_language: string
}

export interface AuditEntry {
  id: string
  user_id: string | null
  action: string
  entity_type: string
  entity_id: string
  created_at: string
}
