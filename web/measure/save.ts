import { mkdirSync, writeFileSync } from 'node:fs'
import { arch, platform } from 'node:os'

export function save(name: string, milliseconds: number[], about: Record<string, unknown>) {
  const sorted = milliseconds.toSorted((a, b) => a - b)
  const at = (share: number) => Math.round(sorted[Math.ceil(sorted.length * share) - 1] ?? NaN)
  const result = {
    ...about,
    times: sorted.length,
    median_ms: at(0.5),
    p95_ms: at(0.95),
    slowest_ms: at(1),
    measured_on: new Date().toLocaleDateString('sv'),
    machine: `${platform()} ${arch()}`,
  }
  const folder = new URL('../../docs/measurements/', import.meta.url)
  mkdirSync(folder, { recursive: true })
  writeFileSync(new URL(`${name}.json`, folder), `${JSON.stringify(result, null, 2)}\n`)
  process.stdout.write(`${name} ${JSON.stringify(result, null, 2)}\n`)
}
