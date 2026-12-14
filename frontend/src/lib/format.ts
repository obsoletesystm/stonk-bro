const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

// "$1,234.50" and "-$3.16": always two decimals, minus sign before the dollar sign
export const money = (n: number) => currency.format(n)

// Which currency a listing's own price is in, from its suffix, as currency_of does in the API.
// Other exchanges get no label: calling them USD would be wrong.
export const currencyOf = (symbol: string) =>
  /\.(TO|V|CN|NE)$/i.test(symbol) ? 'CAD' : symbol.includes('.') ? '' : 'USD'

// "$14.13 CAD": a bare $ does not say which dollar
export const price = (n: number, symbol: string) => `$${n.toFixed(2)} ${currencyOf(symbol)}`.trim()

// "Prices updated 2:05 p.m.", with the date when that was not today
export const pricesUpdated = (iso: string) => {
  const at = new Date(iso)
  const time = at.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  const today = at.toDateString() === new Date().toDateString()
  return `Prices updated ${today ? time : `${at.toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${time}`}`
}
