import { formatAmount, formatDate, parseAmount } from './format.ts'

test.each([
  ['1.15', 115],
  ['12,34,567.5', 123456750],
  ['-700', -70000],
  ['−0.05', -5],
  ['0', 0],
  ['-0', 0],
])('%s is %i', (text, minor) => expect(parseAmount(text)).toBe(minor))

test.each(['', 'abc', '1.234', '1e5', '--1', '.5', '9999999999999'])('"%s" is no amount', (text) =>
  expect(parseAmount(text)).toBeNull(),
)

test('amounts and dates', () => {
  expect(formatAmount(123456789, 'INR')).toBe('12,34,567.89')
  expect(formatAmount(-123456789, 'USD')).toBe('-1,234,567.89')
  expect(formatDate('2024-02-29')).toBe('29 Feb 2024')
})
