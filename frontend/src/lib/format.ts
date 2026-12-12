const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

// "$1,234.50" and "-$3.16": always two decimals, minus sign before the dollar sign
export const money = (n: number) => currency.format(n)
