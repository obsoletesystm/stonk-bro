"""Portfolio business logic"""
from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy.orm import Session
from typing import List, Optional
from fastapi import HTTPException, status
from app.services.data_fetcher import DataFetcher

from app.models.portfolio import Portfolio, PortfolioHolding, Transaction, TransactionType
from app.schemas.portfolio import (
    PortfolioCreate,
    PortfolioUpdate,
    HoldingCreate,
    HoldingUpdate,
    TransactionCreate,
    PortfolioPerformance,
    HoldingResponse
)


def _d(x) -> Decimal:
    """Float or Decimal to Decimal without binary float noise."""
    return Decimal(str(x))


# Canadian exchanges. A holding's currency comes from its symbol: holdings do not store one.
# The Wealthsimple import gives a CAD trade a .TO suffix and leaves a USD trade as the plain US symbol.
CAD_SUFFIXES = (".TO", ".V", ".CN", ".NE")


def currency_of(symbol: str) -> str:
    return "CAD" if symbol.upper().endswith(CAD_SUFFIXES) else "USD"


_SHARES_Q = Decimal("0.00000001")
_MONEY_Q = Decimal("0.000001")


class PortfolioService:
    """Service for portfolio operations"""

    @staticmethod
    def create_portfolio(db: Session, portfolio: PortfolioCreate) -> Portfolio:
        """Create a new portfolio"""
        db_portfolio = Portfolio(
            name=portfolio.name,
            description=portfolio.description,
            is_tfsa=portfolio.is_tfsa
        )
        db.add(db_portfolio)
        db.commit()
        db.refresh(db_portfolio)
        return db_portfolio

    @staticmethod
    def get_portfolio(db: Session, portfolio_id: int) -> Optional[Portfolio]:
        """Get portfolio by ID"""
        return db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()

    @staticmethod
    def get_portfolios(db: Session, skip: int = 0, limit: int = 100) -> List[Portfolio]:
        """Get all portfolios"""
        return db.query(Portfolio).offset(skip).limit(limit).all()

    @staticmethod
    def update_portfolio(db: Session, portfolio_id: int, portfolio: PortfolioUpdate) -> Optional[Portfolio]:
        """Update portfolio"""
        db_portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
        if not db_portfolio:
            return None

        update_data = portfolio.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(db_portfolio, field, value)

        db.commit()
        db.refresh(db_portfolio)
        return db_portfolio

    @staticmethod
    def delete_portfolio(db: Session, portfolio_id: int) -> bool:
        """Delete portfolio"""
        db_portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
        if not db_portfolio:
            return False

        db.delete(db_portfolio)
        db.commit()
        return True

    # Holdings
    @staticmethod
    def get_holdings(db: Session, portfolio_id: int) -> List[PortfolioHolding]:
        """Get all holdings for a portfolio"""
        return db.query(PortfolioHolding).filter(
            PortfolioHolding.portfolio_id == portfolio_id
        ).all()

    @staticmethod
    def get_holding(db: Session, holding_id: int) -> Optional[PortfolioHolding]:
        """Get specific holding"""
        return db.query(PortfolioHolding).filter(PortfolioHolding.id == holding_id).first()

    @staticmethod
    def create_holding(db: Session, holding: HoldingCreate) -> PortfolioHolding:
        """Create a new holding"""
        # Check if portfolio exists
        portfolio = db.query(Portfolio).filter(Portfolio.id == holding.portfolio_id).first()
        if not portfolio:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Portfolio {holding.portfolio_id} not found"
            )

        # Check if holding already exists
        existing = db.query(PortfolioHolding).filter(
            PortfolioHolding.portfolio_id == holding.portfolio_id,
            PortfolioHolding.symbol == holding.symbol.upper()
        ).first()

        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Holding for {holding.symbol} already exists in this portfolio"
            )

        db_holding = PortfolioHolding(
            portfolio_id=holding.portfolio_id,
            symbol=holding.symbol.upper(),
            shares=holding.shares,
            average_cost=holding.average_cost
        )
        db.add(db_holding)
        db.commit()
        db.refresh(db_holding)
        return db_holding

    @staticmethod
    def update_holding(db: Session, holding_id: int, holding: HoldingUpdate) -> Optional[PortfolioHolding]:
        """Update holding"""
        db_holding = db.query(PortfolioHolding).filter(PortfolioHolding.id == holding_id).first()
        if not db_holding:
            return None

        update_data = holding.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(db_holding, field, value)

        db.commit()
        db.refresh(db_holding)
        return db_holding

    @staticmethod
    def delete_holding(db: Session, holding_id: int) -> bool:
        """Delete holding"""
        db_holding = db.query(PortfolioHolding).filter(PortfolioHolding.id == holding_id).first()
        if not db_holding:
            return False

        db.delete(db_holding)
        db.commit()
        return True

    # Transactions
    @staticmethod
    def create_transaction(db: Session, transaction: TransactionCreate) -> Transaction:
        """Create a transaction and update holdings"""
        # Check if portfolio exists
        portfolio = db.query(Portfolio).filter(Portfolio.id == transaction.portfolio_id).first()
        if not portfolio:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Portfolio {transaction.portfolio_id} not found"
            )

        symbol = transaction.symbol.upper()
        shares = _d(transaction.shares)
        price = _d(transaction.price_per_share)
        fees = _d(transaction.fees)
        is_buy = transaction.transaction_type == TransactionType.BUY
        is_sell = transaction.transaction_type == TransactionType.SELL
        if not (is_buy or is_sell):
            # Dividends, splits and transfers change no holding, and total_amount below would store them as a purchase
            raise HTTPException(
                status_code=422,
                detail=f"Transaction type {transaction.transaction_type.value} is not supported. Only buy and sell are."
            )

        # Buy pays fees on top, sell receives proceeds minus fees
        gross = shares * price
        total_amount = gross - fees if is_sell else gross + fees

        holding = db.query(PortfolioHolding).filter(
            PortfolioHolding.portfolio_id == transaction.portfolio_id,
            PortfolioHolding.symbol == symbol
        ).first()

        if is_buy:
            if holding:
                total_shares = _d(holding.shares) + shares
                holding.average_cost = ((_d(holding.shares) * _d(holding.average_cost) + total_amount)
                                        / total_shares).quantize(_MONEY_Q)
                holding.shares = total_shares.quantize(_SHARES_Q)
            else:
                db.add(PortfolioHolding(
                    portfolio_id=transaction.portfolio_id,
                    symbol=symbol,
                    shares=shares.quantize(_SHARES_Q),
                    average_cost=(total_amount / shares).quantize(_MONEY_Q)
                ))
        elif is_sell:
            if not holding:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"No holding found for {transaction.symbol}"
                )
            if _d(holding.shares) < shares:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Insufficient shares. Have {holding.shares}, trying to sell {transaction.shares}"
                )

            remaining = (_d(holding.shares) - shares).quantize(_SHARES_Q)
            if remaining == 0:
                db.delete(holding)
            else:
                holding.shares = remaining

        db_transaction = Transaction(
            portfolio_id=transaction.portfolio_id,
            symbol=symbol,
            transaction_type=transaction.transaction_type,
            shares=shares,
            price_per_share=price,
            total_amount=total_amount.quantize(_MONEY_Q),
            fees=fees,
            transaction_date=transaction.transaction_date,
            notes=transaction.notes
        )
        db.add(db_transaction)

        db.commit()
        db.refresh(db_transaction)
        return db_transaction

    @staticmethod
    def shares_before(db: Session, symbol: str, day: date) -> float:
        """Shares held across all portfolios at the start of `day`: what a dividend with that ex-date pays on.

        A purchase on the ex-date itself does not qualify. A holding entered without any transaction
        counts at its current shares (shortcut: it may include shares bought after the ex-date).
        """
        symbol = symbol.upper()
        cutoff = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        txs = db.query(Transaction).filter(
            Transaction.symbol == symbol,
            Transaction.transaction_type.in_([TransactionType.BUY, TransactionType.SELL]),
        ).all()
        if not txs:
            return float(sum(h.shares for h in db.query(PortfolioHolding).filter(PortfolioHolding.symbol == symbol)))
        total = Decimal(0)
        for t in txs:
            when = t.transaction_date if t.transaction_date.tzinfo else t.transaction_date.replace(tzinfo=timezone.utc)
            if when < cutoff:
                total += _d(t.shares) if t.transaction_type == TransactionType.BUY else -_d(t.shares)
        return float(max(total, Decimal(0)))

    @staticmethod
    def get_transactions(db: Session, portfolio_id: int, skip: int = 0, limit: int = 100) -> List[Transaction]:
        """Get transactions for a portfolio"""
        return db.query(Transaction).filter(
            Transaction.portfolio_id == portfolio_id
        ).order_by(Transaction.transaction_date.desc()).offset(skip).limit(limit).all()

    @staticmethod
    def get_portfolio_performance(db: Session, portfolio_id: int, cache=None) -> PortfolioPerformance:
        """Calculate portfolio performance. Prices come through the 5 minute quote cache."""
        portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
        if not portfolio:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Portfolio {portfolio_id} not found"
            )

        holdings = db.query(PortfolioHolding).filter(
            PortfolioHolding.portfolio_id == portfolio_id
        ).all()

        total_value = 0.0
        total_cost = 0.0
        holdings_response = []
        unconverted = []
        quotes = DataFetcher(db, cache)

        # Totals are in CAD, the TFSA's currency. A USD holding is converted at today's rate, so a
        # currency gain or loss on it is not shown (shortcut: cost is not converted at the rate of its day).
        usd_cad = None
        fetched = []  # fetched_at of each quote used
        if any(currency_of(h.symbol) == "USD" for h in holdings):
            try:
                rate_quote = quotes.fetch_quote_yfinance("USDCAD=X", rate_limit=False)
                usd_cad = float(rate_quote["close"]) if rate_quote else None
                if rate_quote:
                    fetched.append(rate_quote.get("fetched_at"))
            except Exception:
                pass  # no rate: USD holdings are left out of the totals and listed below

        for holding in holdings:
            currency = currency_of(holding.symbol)
            to_cad = 1.0 if currency == "CAD" else usd_cad
            if to_cad is None:
                unconverted.append(holding.symbol)

            current_price = None
            try:
                quote = quotes.fetch_quote_yfinance(holding.symbol, rate_limit=False)
                if quote:
                    current_price = float(quote["close"])
                    fetched.append(quote.get("fetched_at"))
            except Exception:
                pass  # no price: the holding is counted at cost below and shown without a price

            cost = holding.shares * holding.average_cost
            if to_cad is not None:
                total_cost += cost * to_cad

            if current_price is None:
                # Count at cost so a missing price is not a loss, but leave price, value and
                # gain empty so the row is not mistaken for a priced one that did not move
                if to_cad is not None:
                    total_value += cost * to_cad
                current_value = gain_loss = gain_loss_percent = None
            else:
                current_value = holding.shares * current_price
                if to_cad is not None:
                    total_value += current_value * to_cad
                gain_loss = current_value - cost
                gain_loss_percent = (gain_loss / cost * 100) if cost > 0 else 0.0

            holdings_response.append(HoldingResponse(
                id=holding.id,
                portfolio_id=holding.portfolio_id,
                symbol=holding.symbol,
                currency=currency,
                shares=holding.shares,
                average_cost=holding.average_cost,
                current_price=current_price,
                current_value=current_value,
                total_cost=cost,
                gain_loss=gain_loss,
                gain_loss_percent=gain_loss_percent,
                created_at=holding.created_at,
                updated_at=holding.updated_at
            ))

        total_gain_loss = total_value - total_cost
        total_gain_loss_percent = (total_gain_loss / total_cost * 100) if total_cost > 0 else 0.0

        return PortfolioPerformance(
            portfolio_id=portfolio.id,
            portfolio_name=portfolio.name,
            total_value=total_value,
            total_cost=total_cost,
            total_gain_loss=total_gain_loss,
            total_gain_loss_percent=total_gain_loss_percent,
            holdings_count=len(holdings),
            usd_cad_rate=usd_cad,
            unconverted_symbols=unconverted,
            # unknown if any quote has no time (cached by an older version): a newer one would overstate it
            prices_as_of=min(fetched) if fetched and all(fetched) else None,
            holdings=holdings_response
        )
