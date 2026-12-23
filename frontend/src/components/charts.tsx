import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

interface Row {
  label: string
  value: number
}

/** Ranked magnitudes. Every bar shows its value, so no axis or tooltip is needed. */
export function BarList({ rows, empty }: { rows: Row[]; empty: string }) {
  if (!rows.length) return <p className="text-sm text-muted-foreground">{empty}</p>
  const max = Math.max(...rows.map((row) => row.value), 1)
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => (
        <li key={row.label} className="text-sm">
          <div className="mb-1 flex justify-between gap-3">
            <span className="min-w-0 truncate" title={row.label}>
              {row.label}
            </span>
            <span className="tabular-nums">{row.value.toLocaleString()}</span>
          </div>
          <div className="h-2 bg-viz" style={{ width: `${(100 * row.value) / max}%` }} />
        </li>
      ))}
    </ul>
  )
}

const shortDate = (value: string) =>
  new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

/** Fills missing days with zero so gaps in time stay visible. */
function fillDays(rows: { date: string; value: number }[]) {
  if (!rows.length) return []
  const byDate = new Map(rows.map((row) => [row.date, row.value]))
  const filled = []
  const day = new Date(`${rows[0].date}T00:00:00Z`)
  const end = new Date(`${rows[rows.length - 1].date}T00:00:00Z`)
  for (; day <= end && filled.length < 400; day.setUTCDate(day.getUTCDate() + 1)) {
    const date = day.toISOString().slice(0, 10)
    filled.push({ date, value: byDate.get(date) ?? 0 })
  }
  return filled
}

export function DailyColumns({ rows, unit, empty }: { rows: { date: string; value: number }[]; unit: string; empty: string }) {
  const data = fillDays(rows)
  if (!data.length) return <p className="text-sm text-muted-foreground">{empty}</p>
  return (
    <div role="img" aria-label={`${unit} per day. The table lists each value.`}>
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
          <XAxis
            dataKey="date"
            tickFormatter={shortDate}
            tickLine={false}
            axisLine={{ stroke: 'var(--viz-axis)' }}
            tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }}
            minTickGap={32}
          />
          <YAxis
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            width={52}
            tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }}
            tickFormatter={(value: number) => (value >= 10_000 ? `${value / 1000}K` : value.toLocaleString())}
          />
          <Tooltip
            cursor={{ fill: 'var(--muted)' }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
                  <p className="text-muted-foreground">{shortDate(String(payload[0].payload.date))}</p>
                  <p className="font-medium">
                    {Number(payload[0].value).toLocaleString()} {unit}
                  </p>
                </div>
              ) : null
            }
          />
          <Bar dataKey="value" fill="var(--viz)" maxBarSize={24} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
      <details className="mt-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer">Show as table</summary>
        <table className="mt-2">
          <tbody>
            {data.map((row) => (
              <tr key={row.date}>
                <th scope="row" className="pr-6 text-left font-normal">
                  {shortDate(row.date)}
                </th>
                <td className="text-right tabular-nums">{row.value.toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}
