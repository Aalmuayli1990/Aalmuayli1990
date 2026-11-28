"""Fast, free SEC EDGAR helpers using edgartools (no API key required)."""

from pathlib import Path
import pandas as pd
from edgar import Company, search_filings, set_identity

DEFAULT_IDENTITY = "abdullah.almuayli@gmail.com"


def fetch_company_filings(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    years_10k: int = 5,
    include_latest_10q: bool = True,
    out_dir: str | Path = "filings",
) -> list[Path]:
    """Download recent 10-K filings and the latest 10-Q filing as Markdown."""
    set_identity(identity)
    company = Company(ticker)
    target_dir = Path(out_dir) / ticker.upper()
    target_dir.mkdir(parents=True, exist_ok=True)

    saved: list[Path] = []

    for filing in company.get_filings(form="10-K").head(years_10k):
        path = target_dir / f"{ticker.upper()}_10K_{filing.filing_date}.md"
        path.write_text(filing.markdown(), encoding="utf-8")
        saved.append(path)

    if include_latest_10q:
        latest_10q = company.get_filings(form="10-Q").latest()
        if latest_10q is not None:
            path = target_dir / f"{ticker.upper()}_10Q_{latest_10q.filing_date}.md"
            path.write_text(latest_10q.markdown(), encoding="utf-8")
            saved.append(path)

    return saved


def get_financial_statements(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    statement: str = "income",
    form: str = "10-K",
) -> pd.DataFrame:
    """Fetch exact as-reported XBRL financial statement ('income', 'balance', 'cash_flow')."""
    set_identity(identity)
    xbrl = Company(ticker).get_filings(form=form).latest().xbrl()
    stmts = xbrl.statements

    mapping = {
        "income": stmts.income_statement,
        "balance": stmts.balance_sheet,
        "cash_flow": stmts.cash_flow_statement,
    }
    if statement not in mapping:
        raise ValueError(f"statement must be one of {list(mapping)}")

    return mapping[statement]().to_dataframe()


def get_insider_trades(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    limit: int = 10,
) -> pd.DataFrame:
    """Fetch recent Form 4 insider trading transactions as a DataFrame."""
    set_identity(identity)
    filings = Company(ticker).get_filings(form="4").head(limit)
    frames = []
    for filing in filings:
        obj = filing.obj()
        if obj is not None and hasattr(obj, "to_dataframe"):
            df = obj.to_dataframe()
            if not df.empty:
                df["filing_date"] = filing.filing_date
                frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def get_proxy(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    out_dir: str | Path = "filings",
) -> Path | None:
    """Download the latest DEF 14A proxy statement as Markdown."""
    set_identity(identity)
    filing = Company(ticker).get_filings(form="DEF 14A").latest()
    if filing is None:
        return None
    target_dir = Path(out_dir) / ticker.upper()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{ticker.upper()}_DEF14A_{filing.filing_date}.md"
    path.write_text(filing.markdown(), encoding="utf-8")
    return path


def get_8k_and_ex99(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    limit: int = 5,
    out_dir: str | Path = "filings",
) -> list[Path]:
    """Download recent 8-K filings as Markdown and any EX-99 exhibit attachments."""
    set_identity(identity)
    target_dir = Path(out_dir) / ticker.upper() / "8K"
    target_dir.mkdir(parents=True, exist_ok=True)

    saved: list[Path] = []
    for filing in Company(ticker).get_filings(form="8-K").head(limit):
        md_path = target_dir / f"{ticker.upper()}_8K_{filing.filing_date}_{filing.accession_number}.md"
        md_path.write_text(filing.markdown(), encoding="utf-8")
        saved.append(md_path)

        for att in filing.attachments:
            if "99" in (att.document_type or ""):
                ext = Path(att.document or "exhibit.htm").suffix or ".htm"
                ex_path = target_dir / f"{ticker.upper()}_{filing.filing_date}_{att.document_type}{ext}"
                content = att.download()
                if isinstance(content, bytes):
                    ex_path.write_bytes(content)
                else:
                    ex_path.write_text(str(content), encoding="utf-8")
                saved.append(ex_path)

    return saved


def get_13f_holdings(
    ticker_or_cik: str,
    identity: str = DEFAULT_IDENTITY,
) -> pd.DataFrame:
    """Fetch the latest 13F-HR institutional holdings as a DataFrame."""
    set_identity(identity)
    filing = Company(ticker_or_cik).get_filings(form="13F-HR").latest()
    if filing is None:
        return pd.DataFrame()
    obj = filing.obj()
    return obj.holdings if hasattr(obj, "holdings") else pd.DataFrame()


def search_sec_filings(
    query: str,
    identity: str = DEFAULT_IDENTITY,
    forms: str | list[str] = "10-K",
    start_date: str | None = None,
    limit: int = 10,
) -> list[dict]:
    """Full-text search across SEC EDGAR filings."""
    set_identity(identity)
    kwargs = {"forms": forms}
    if start_date:
        kwargs["start_date"] = start_date
    results = search_filings(query, **kwargs)
    hits = []
    for hit in results[:limit]:
        hits.append(
            {
                "company": hit.company,
                "form": hit.form,
                "filed": hit.filed,
                "accession_number": hit.accession_number,
            }
        )
    return hits


def list_footnotes(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    form: str = "10-K",
) -> list[str]:
    """List all XBRL footnote role names in the latest filing."""
    set_identity(identity)
    xbrl = Company(ticker).get_filings(form=form).latest().xbrl()
    return [n.role_or_type for n in xbrl.statements.notes()]


def get_footnote(
    ticker: str,
    keyword: str,
    identity: str = DEFAULT_IDENTITY,
    form: str = "10-K",
) -> pd.DataFrame:
    """Fetch a 10-K/10-Q footnote matching `keyword` (e.g. 'debt', 'revenue', 'leases') as a DataFrame."""
    set_identity(identity)
    xbrl = Company(ticker).get_filings(form=form).latest().xbrl()
    matches = [
        n for n in xbrl.statements.notes()
        if keyword.lower() in (n.role_or_type or "").lower()
    ]
    if not matches:
        raise ValueError(f"No footnote matching {keyword!r} found for {ticker}.")
    return matches[0].to_dataframe()


if __name__ == "__main__":
    # Quick smoke test for AAPL
    df_inc = get_financial_statements("AAPL", statement="income")
    print("Income statement shape:", df_inc.shape)
    df_ins = get_insider_trades("AAPL", limit=3)
    print("Insider trades shape:", df_ins.shape)
    df_debt = get_footnote("AAPL", "debt")
    print("Debt footnote shape:", df_debt.shape)
