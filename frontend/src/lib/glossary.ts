// Plain explanations of the words the app uses. `short` is the hover text, `more` is shown on click and on the Learn page.
export interface Entry {
  title: string
  short: string
  more: string[]
}

export const glossary = {
  stock: {
    title: 'Stock',
    short: 'A small share of ownership in a company.',
    more: [
      'Owning a stock (also called a share) means owning a piece of the company. Its price moves as buyers and sellers change their minds about what the company is worth.',
      'You can make money if the price rises, or if the company pays dividends. You can lose money too, up to everything you put in.',
    ],
  },
  etf: {
    title: 'ETF (exchange-traded fund)',
    short: 'A basket of many investments that trades like one stock.',
    more: [
      'An ETF holds many stocks or bonds. Buying one unit gives you a small slice of all of them.',
      'The fund charges a yearly fee, called the management expense ratio (MER). It is taken from the fund, so you never see a bill, but it lowers your return.',
    ],
  },
  diversification: {
    title: 'Diversification',
    short: 'Spreading money across many investments so one bad one hurts less.',
    more: [
      'If all your money is in one company, its bad news is your bad news. Spreading across companies, industries and countries lowers that risk.',
      'It does not remove risk. Most stocks can fall together.',
    ],
  },
  volume: {
    title: 'Volume',
    short: 'How many shares changed hands.',
    more: [
      'High volume means many people are trading. A big price move on high volume usually reflects more agreement than the same move on very little.',
      'Very low volume can make a stock harder to sell at the price you see.',
    ],
  },
  marketCap: {
    title: 'Market cap',
    short: 'What the whole company is worth at the current share price.',
    more: [
      'Share price multiplied by the number of shares. It measures company size better than share price does: a $10 stock can belong to a bigger company than a $500 stock.',
    ],
  },
  peRatio: {
    title: 'P/E ratio',
    short: 'Share price divided by yearly earnings per share.',
    more: [
      'It shows how much investors pay for each dollar of profit. A P/E of 20 means $20 for every $1 earned in a year.',
      'A high number can mean investors expect growth, or that the stock is expensive. Compare companies in the same industry. A company with no profit has no useful P/E.',
    ],
  },
  dividendYield: {
    title: 'Dividend yield',
    short: 'Yearly dividends as a percentage of the share price.',
    more: [
      'A dividend is money a company pays its shareholders. A $50 stock paying $2 a year yields 4%.',
      'A very high yield can be a warning: the yield also rises when the price falls, and dividends can be cut.',
    ],
  },
  exDividend: {
    title: 'Ex-dividend date',
    short: 'The first day the stock trades without its next dividend.',
    more: [
      'You get the dividend only if you own the stock before this date. Buy on or after it and the dividend goes to the seller.',
      'The company announces a dividend, the declaration, weeks before this date. The payment follows on the pay date.',
    ],
  },
  totalValue: {
    title: 'Total value',
    short: 'What your holdings are worth at current prices.',
    more: [
      'Shares times current price, added up over your holdings. It changes as prices change, and nothing is locked in until you sell.',
      'US stocks are turned into Canadian dollars at today’s exchange rate. If a price cannot be loaded, that stock is counted at its cost.',
    ],
  },
  totalCost: {
    title: 'Total cost',
    short: 'The cost of the shares you still hold.',
    more: [
      'Shares times average cost, added up over your holdings.',
      'US stocks are turned into Canadian dollars at today’s exchange rate, so the total is not the exact Canadian money you spent.',
    ],
  },
  averageCost: {
    title: 'Average cost',
    short: 'The average you paid per share, including any fees.',
    more: ['If you buy 10 shares at $20 and later 10 more at $30, your average cost is $25. A $10 fee on those purchases would make it $25.50.'],
  },
  gainLoss: {
    title: 'Gain/Loss',
    short: 'Current value minus what you paid.',
    more: [
      'This is an unrealized gain or loss: it becomes real only when you sell. Dividends you received are not included here.',
      'Return % is the same amount as a percentage of what you paid.',
    ],
  },
  sentiment: {
    title: 'News sentiment',
    short: 'Whether recent news reads as good or bad, from -1 to +1.',
    more: [
      'An AI model on your server scores each article. Above 0.15 counts as positive, below -0.15 as negative, and in between as neutral.',
      'It reads the tone of the text. It can be wrong, and it does not tell you where the price will go.',
    ],
  },
  prediction: {
    title: 'AI prediction',
    short: 'A model’s guess from past prices. Not advice.',
    more: [
      'The model looks for patterns in past data. Markets react to events no model can see coming, so treat the result as a weak hint.',
      'It is shown only when the model tested better than guessing that the price will not change. Past accuracy does not promise future accuracy.',
      'When a confidence is shown, it says how strongly the model leans one way. It is not the chance of being right.',
    ],
  },
  tfsaRoom: {
    title: 'TFSA contribution room',
    short: 'How much you can still put into your TFSA without penalty.',
    more: [
      'A Tax-Free Savings Account lets investments grow, and be withdrawn, without Canadian tax. Unused room carries forward each year.',
      'Money you withdraw is added back to your room on January 1 of the next year, not right away. Going over your room costs 1% a month on the excess.',
      'Losses in a TFSA cannot be used to lower your taxes, and the United States still withholds tax on dividends from US stocks held in one.',
    ],
  },
  alert: {
    title: 'Alert',
    short: 'A line you set on a price or the news. The app marks the alert Triggered when it is crossed.',
    more: ['An alert only tells you something happened. It does not buy or sell anything.'],
  },
} satisfies Record<string, Entry>

export type TermKey = keyof typeof glossary
