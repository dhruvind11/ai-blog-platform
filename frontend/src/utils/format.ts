const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })

export const formatDateTime = (value: string | null) => (value ? dateTime.format(new Date(value)) : 'Never')
export const formatDate = (value: string | null) => (value ? dateOnly.format(new Date(value)) : 'Unknown')

export function timeAgo(value: string): string {
  const seconds = (new Date(value).getTime() - Date.now()) / 1000
  for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]] as const) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit)
  }
  return 'just now'
}

/** Missing figures say so. They are never shown as zero. */
export const formatNumber = (value: number | null | undefined) =>
  value === null || value === undefined ? 'Not reported' : value.toLocaleString()

export function formatCost(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return 'Not available'
  const amount = Number(value)
  return `$${amount.toFixed(amount > 0 && amount < 1 ? 4 : 2)}`
}

export const formatBytes = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`

/** "fact_checking" becomes "Fact checking". */
export function humanize(value: string): string {
  const text = value.replaceAll('_', ' ').replace(/\bseo\b/i, 'SEO')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const splitList = (value: string) =>
  value
    .split(/[\n,]/)
    .map((item) => item.trim())
    .filter(Boolean)

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const saveText = (text: string, filename: string, type = 'text/plain') =>
  saveBlob(new Blob([text], { type: `${type};charset=utf-8` }), filename)
