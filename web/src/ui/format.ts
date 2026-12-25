import type { Loan } from '@/api/types.ts'

type Currency = Loan['currency']

/** Whole paise or cents, shown the way the currency's readers write it: 12,34,567.00 or 1,234,567.00. */
export function formatAmount(minor: number, currency: Currency): string {
  const locale = currency === 'INR' ? 'en-IN' : 'en-US'
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(minor / 100)
}

/** What a person typed, as whole paise or cents. Works on the digits, because 1.15 * 100 is not 115. */
export function parseAmount(text: string): number | null {
  const match = /^([-−]?)(\d{1,12})(?:\.(\d{1,2}))?$/.exec(text.replace(/[,\s]/g, ''))
  if (!match) return null
  const [, sign, whole = '', cents = ''] = match
  const value = Number(whole) * 100 + Number(cents.padEnd(2, '0'))
  return sign && value !== 0 ? -value : value
}

const day = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})
/** A date without a time belongs to no time zone, so it is read and shown in the same one. */
export const formatDate = (iso: string) => day.format(new Date(`${iso}T00:00:00Z`))

const longDay = new Intl.DateTimeFormat('en-GB', { dateStyle: 'long' })
export const formatLongDate = (iso: string) => longDay.format(new Date(iso))

const clock = new Intl.DateTimeFormat('en-GB', { timeStyle: 'medium' })
export const formatTime = (iso: string) => clock.format(new Date(iso))

export const plural = (count: number, one: string, many = `${one}s`) =>
  `${count.toLocaleString('en-US')} ${count === 1 ? one : many}`
