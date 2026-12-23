import { cn } from '@/lib/utils'

/** The frame takes the surrounding text colour, so the mark works in both modes. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" shapeRendering="crispEdges" className={cn('size-7 shrink-0', className)} aria-hidden>
      <path fill="currentColor" d="M2 2H30V30H2ZM6 6V26H26V6Z" />
      <path fill="currentColor" d="M10 10H22V13H10ZM10 15H22V18H10Z" />
      <path className="fill-gold" d="M10 20H17V23H10Z" />
    </svg>
  )
}
