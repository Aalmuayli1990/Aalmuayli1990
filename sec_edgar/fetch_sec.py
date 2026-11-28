"""Fast, free SEC EDGAR helpers using edgartools (no API key required).

Includes:
- Google Drive connectivity (US Stocks/<TICKER>/edgar/ under INVESTMENT_ROOT)
- Normalized SEC XBRL facts (multi-year/quarterly financials, raw concept history,
  available concepts, dividends, shares outstanding, company profile)
- Filing downloads (10-K, 10-Q, DEF 14A, 8-K + EX-99, Form 4, 13F-HR, footnotes)
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
from edgar import Company, search_filings, set_identity

DEFAULT_IDENTITY = os.environ.get("SEC_USER_AGENT") or "abdullah.almuayli@gmail.com"
DEFAULT_INVESTMENT_ROOT = (
    os.environ.get("INVESTMENT_ROOT")
    or "/Users/abdullahalmuayli/Library/CloudStorage/GoogleDrive-abdullah.almuayli@gmail.com/My Drive/ملفاتي/investment"
)
FORBIDDEN_PATH_MARKERS = ("onedrive", "lost_and_found", "drivefs")


# ---------------------------------------------------------------------------
# Google Drive connectivity
# ---------------------------------------------------------------------------

def validate_investment_root(path: str | Path) -> Path:
    """Ensure the target root is inside the user's Google Drive 'My Drive' folder."""
    raw = str(path or "").strip()
    if not raw:
        raise ValueError("INVESTMENT_ROOT is empty")
    p = Path(raw).expanduser()
    real = p.resolve() if p.exists() else p
    for candidate in {str(p), str(real)}:
        lowered = candidate.lower()
        for marker in FORBIDDEN_PATH_MARKERS:
            if marker in lowered:
                raise ValueError(f"Refusing path containing {marker!r}: {candidate}")
    for candidate_path in {p, real}:
        if "My Drive" not in candidate_path.parts:
            raise ValueError(
                "INVESTMENT_ROOT must be inside a 'My Drive' folder (Google Drive for desktop)"
            )
    return p


def _validate_segment(name: str) -> str:
    n = (name or "").strip()
    if not n or "/" in n or "\\" in n or n in (".", ".."):
        raise ValueError(f"Invalid path segment: {name!r}")
    return n


def get_drive_edgar_dir(
    ticker: str,
    subfolder: str | None = None,
    investment_root: str | Path | None = None,
) -> Path:
    """Resolve <INVESTMENT_ROOT>/US Stocks/<TICKER>/edgar[/<subfolder>]."""
    root = validate_investment_root(investment_root or DEFAULT_INVESTMENT_ROOT)
    clean_ticker = _validate_segment(ticker.upper())
    target = root / "US Stocks" / clean_ticker / "edgar"
    if subfolder:
        target = target / _validate_segment(subfolder)
    validate_investment_root(target)
    return target


def ensure_us_stock_folder(
    ticker: str,
    investment_root: str | Path | None = None,
) -> Path:
    """Create and return <INVESTMENT_ROOT>/US Stocks/<TICKER>/edgar."""
    target = get_drive_edgar_dir(ticker, investment_root=investment_root)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _resolve_output_dir(
    ticker: str,
    out_dir: str | Path | None,
    subfolder: str | None = "filings",
    use_drive: bool = True,
    investment_root: str | Path | None = None,
) -> Path:
    if out_dir is not None:
        target = Path(out_dir) / ticker.upper()
        if subfolder and subfolder != "filings":
            target = target / subfolder
        target.mkdir(parents=True, exist_ok=True)
        return target
    if use_drive:
        target = get_drive_edgar_dir(ticker, subfolder=subfolder, investment_root=investment_root)
        target.mkdir(parents=True, exist_ok=True)
        return target
    target = Path("filings") / ticker.upper()
    if subfolder and subfolder != "filings":
        target = target / subfolder
    target.mkdir(parents=True, exist_ok=True)
    return target


def list_saved_files(
    ticker: str,
    subfolder: str | None = None,
    investment_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List saved files in <INVESTMENT_ROOT>/US Stocks/<TICKER>/edgar[/<subfolder>]."""
    d = get_drive_edgar_dir(ticker, subfolder=subfolder, investment_root=investment_root)
    if not d.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(d.iterdir()):
        if p.is_file():
            st = p.stat()
            out.append(
                {
                    "name": p.name,
                    "size": st.st_size,
                    "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
                    "path": str(p),
                }
            )
    return out


def read_saved_file(
    ticker: str,
    filename: str,
    subfolder: str | None = None,
    investment_root: str | Path | None = None,
) -> str:
    """Read a saved text/JSON/Markdown file from the ticker's Drive edgar folder."""
    d = get_drive_edgar_dir(ticker, subfolder=subfolder, investment_root=investment_root)
    target = d / _validate_segment(filename)
    if not target.is_file():
        raise FileNotFoundError(f"File {filename!r} not found at {target}")
    return target.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Normalized SEC Facts & Company Profile
# ---------------------------------------------------------------------------

def get_company_profile(
    ticker_or_cik: str,
    identity: str = DEFAULT_IDENTITY,
) -> dict[str, Any]:
    """Fetch company metadata (CIK, name, tickers, exchanges, SIC, fiscal year end)."""
    set_identity(identity)
    c = Company(ticker_or_cik)
    data = getattr(c, "data", None)
    return {
        "cik": f"{int(c.cik):010d}",
        "name": c.name,
        "tickers": list(getattr(data, "tickers", None) or ([c.ticker] if hasattr(c, "ticker") else [])),
        "exchanges": list(getattr(data, "exchanges", None) or []),
        "sic": getattr(c, "sic", None),
        "sic_description": getattr(c, "industry", None) or getattr(data, "sic_description", None),
        "fiscal_year_end": getattr(data, "fiscal_year_end", None),
        "state_of_incorporation": getattr(data, "state_of_incorporation", None),
        "entity_type": getattr(data, "entity_type", None),
        "website": getattr(data, "website", None),
    }


def get_normalized_financials(
    ticker_or_cik: str,
    statement: str = "income",
    periods: int = 5,
    annual: bool = True,
    identity: str = DEFAULT_IDENTITY,
) -> pd.DataFrame:
    """Fetch normalized multi-period XBRL facts ('income', 'balance', 'cash_flow')."""
    set_identity(identity)
    facts = Company(ticker_or_cik).get_facts()
    mapping = {
        "income": facts.income_statement,
        "balance": facts.balance_sheet,
        "cash_flow": facts.cash_flow_statement,
        "cashflow": facts.cash_flow_statement,
    }
    if statement not in mapping:
        raise ValueError(f"statement must be one of {list(mapping)}")
    stmt = mapping[statement](periods=periods, annual=annual)
    return stmt.to_dataframe() if hasattr(stmt, "to_dataframe") else pd.DataFrame()


def get_company_facts(
    ticker_or_cik: str,
    concept: str,
    limit: int = 200,
    identity: str = DEFAULT_IDENTITY,
) -> pd.DataFrame:
    """Fetch raw XBRL fact history for a concept (e.g. 'Revenues', 'NetIncomeLoss'), newest first."""
    set_identity(identity)
    facts = Company(ticker_or_cik).get_facts()
    df = facts.query().by_concept(concept).to_dataframe()
    if df is None or df.empty:
        return pd.DataFrame()
    sort_cols = [col for col in ("period_end", "filing_date") if col in df.columns]
    if sort_cols:
        df = df.sort_values(sort_cols, ascending=False)
    return df.head(max(1, min(int(limit), 1000))).reset_index(drop=True)


def list_available_concepts(
    ticker_or_cik: str,
    query: str | None = None,
    limit: int = 200,
    identity: str = DEFAULT_IDENTITY,
) -> list[dict[str, Any]]:
    """List or search XBRL concepts reported by the company."""
    set_identity(identity)
    facts = Company(ticker_or_cik).get_facts()
    if query:
        df = facts.query().by_concept(query).to_dataframe()
    else:
        df = facts.to_dataframe()
    if df is None or df.empty or "concept" not in df.columns:
        return []
    cols = [c for c in ("concept", "label", "unit") if c in df.columns]
    grouped = df[cols].drop_duplicates(subset=["concept"]).sort_values("concept")
    return grouped.head(max(1, min(int(limit), 2000))).to_dict(orient="records")


def get_dividends(
    ticker_or_cik: str,
    limit: int = 20,
    identity: str = DEFAULT_IDENTITY,
) -> pd.DataFrame:
    """Fetch historical dividend per-share and total dividend facts from XBRL."""
    set_identity(identity)
    facts = Company(ticker_or_cik).get_facts()
    frames = []
    for concept in (
        "CommonStockDividendsPerShareDeclared",
        "CommonStockDividendsPerShareCashPaid",
        "PaymentsOfDividends",
        "PaymentsOfDividendsCommonStock",
    ):
        df = facts.query().by_concept(concept).to_dataframe()
        if df is not None and not df.empty:
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    combined = pd.concat(frames, ignore_index=True)
    sort_cols = [col for col in ("period_end", "filing_date") if col in combined.columns]
    if sort_cols:
        combined = combined.sort_values(sort_cols, ascending=False)
    return combined.head(limit).reset_index(drop=True)


def get_shares_outstanding(
    ticker_or_cik: str,
    limit: int = 12,
    identity: str = DEFAULT_IDENTITY,
) -> pd.DataFrame:
    """Fetch reported common shares outstanding history from XBRL/DEI facts."""
    set_identity(identity)
    facts = Company(ticker_or_cik).get_facts()
    df = facts.query().by_concept("EntityCommonStockSharesOutstanding").to_dataframe()
    if df is None or df.empty:
        df = facts.query().by_concept("CommonStockSharesOutstanding").to_dataframe()
    if df is None or df.empty:
        return pd.DataFrame()
    sort_cols = [col for col in ("period_end", "filing_date") if col in df.columns]
    if sort_cols:
        df = df.sort_values(sort_cols, ascending=False)
    return df.head(limit).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Filings, Statements, Insiders, Proxies, 8-K, 13F, Search, Footnotes
# ---------------------------------------------------------------------------

def fetch_company_filings(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    years_10k: int = 5,
    include_latest_10q: bool = True,
    out_dir: str | Path | None = None,
    use_drive: bool = True,
    skip_existing: bool = True,
    investment_root: str | Path | None = None,
) -> list[Path]:
    """Download recent 10-K filings and the latest 10-Q filing as Markdown."""
    set_identity(identity)
    company = Company(ticker)
    target_dir = _resolve_output_dir(
        ticker, out_dir, subfolder="filings", use_drive=use_drive, investment_root=investment_root
    )

    saved: list[Path] = []

    for filing in company.get_filings(form="10-K").head(years_10k):
        path = target_dir / f"{ticker.upper()}_10K_{filing.filing_date}.md"
        if skip_existing and path.exists():
            saved.append(path)
            continue
        path.write_text(filing.markdown(), encoding="utf-8")
        saved.append(path)

    if include_latest_10q:
        latest_10q = company.get_filings(form="10-Q").latest()
        if latest_10q is not None:
            path = target_dir / f"{ticker.upper()}_10Q_{latest_10q.filing_date}.md"
            if not (skip_existing and path.exists()):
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
    out_dir: str | Path | None = None,
    use_drive: bool = True,
    skip_existing: bool = True,
    investment_root: str | Path | None = None,
) -> Path | None:
    """Download the latest DEF 14A proxy statement as Markdown."""
    set_identity(identity)
    filing = Company(ticker).get_filings(form="DEF 14A").latest()
    if filing is None:
        return None
    target_dir = _resolve_output_dir(
        ticker, out_dir, subfolder="filings", use_drive=use_drive, investment_root=investment_root
    )
    path = target_dir / f"{ticker.upper()}_DEF14A_{filing.filing_date}.md"
    if not (skip_existing and path.exists()):
        path.write_text(filing.markdown(), encoding="utf-8")
    return path


def get_8k_and_ex99(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    limit: int = 5,
    out_dir: str | Path | None = None,
    use_drive: bool = True,
    skip_existing: bool = True,
    investment_root: str | Path | None = None,
) -> list[Path]:
    """Download recent 8-K filings as Markdown and any EX-99 exhibit attachments."""
    set_identity(identity)
    target_dir = _resolve_output_dir(
        ticker, out_dir, subfolder="8K", use_drive=use_drive, investment_root=investment_root
    )

    saved: list[Path] = []
    for filing in Company(ticker).get_filings(form="8-K").head(limit):
        md_path = target_dir / f"{ticker.upper()}_8K_{filing.filing_date}_{filing.accession_number}.md"
        if not (skip_existing and md_path.exists()):
            md_path.write_text(filing.markdown(), encoding="utf-8")
        saved.append(md_path)

        for att in filing.attachments:
            if "99" in (att.document_type or ""):
                ext = Path(att.document or "exhibit.htm").suffix or ".htm"
                ex_path = target_dir / f"{ticker.upper()}_{filing.filing_date}_{att.document_type}{ext}"
                if not (skip_existing and ex_path.exists()):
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
) -> list[dict[str, Any]]:
    """Full-text search across SEC EDGAR filings."""
    set_identity(identity)
    kwargs: dict[str, Any] = {"forms": forms}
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


def get_footnote_text(
    ticker: str,
    keyword: str,
    identity: str = DEFAULT_IDENTITY,
    form: str = "10-K",
) -> str:
    """Return the full, unabbreviated verbatim footnote text + tables as reported in the filing."""
    df = get_footnote(ticker, keyword, identity=identity, form=form)
    chunks: list[str] = []
    for col in df.columns:
        if any(ch.isdigit() for ch in str(col)):
            for val in df[col].dropna():
                text = str(val).strip()
                if text and text not in chunks:
                    chunks.append(text)
    if not chunks:
        return df.to_string(index=False)
    return "\n\n".join(chunks)


def export_footnote_markdown(
    ticker: str,
    keyword: str,
    identity: str = DEFAULT_IDENTITY,
    form: str = "10-K",
    out_dir: str | Path | None = None,
    use_drive: bool = True,
    investment_root: str | Path | None = None,
) -> Path:
    """Export a full, unabbreviated footnote (narrative + tables) to a Markdown file."""
    set_identity(identity)
    filing = Company(ticker).get_filings(form=form).latest()
    full_text = get_footnote_text(ticker, keyword, identity=identity, form=form)
    target_dir = _resolve_output_dir(
        ticker, out_dir, subfolder="notes", use_drive=use_drive, investment_root=investment_root
    )
    safe_kw = _validate_segment(keyword.replace(" ", "_"))
    safe_form = form.replace("/", "-")
    path = target_dir / f"{ticker.upper()}_{safe_kw}_{safe_form}_{filing.filing_date}.md"
    md = (
        f"# {ticker.upper()} — {keyword} ({form}, period {filing.period_of_report}, filed {filing.filing_date})\n\n"
        f"```text\n{full_text}\n```\n"
    )
    path.write_text(md, encoding="utf-8")
    return path


def ingest_company_to_drive(
    ticker: str,
    identity: str = DEFAULT_IDENTITY,
    years: int = 5,
    quarters: int = 8,
    save_filings: bool = True,
    investment_root: str | Path | None = None,
) -> dict[str, Any]:
    """Fetch profile, normalized financials, insiders, dividends, shares, and filings to Google Drive."""
    clean_ticker = ticker.upper()
    edgar_dir = ensure_us_stock_folder(clean_ticker, investment_root=investment_root)

    profile = get_company_profile(clean_ticker, identity=identity)
    financials_payload: dict[str, Any] = {"ticker": clean_ticker, "annual": {}, "quarterly": {}}
    for stmt in ("income", "balance", "cash_flow"):
        df_ann = get_normalized_financials(clean_ticker, statement=stmt, periods=years, annual=True, identity=identity)
        df_qtr = get_normalized_financials(clean_ticker, statement=stmt, periods=quarters, annual=False, identity=identity)
        financials_payload["annual"][stmt] = df_ann.to_dict(orient="records")
        financials_payload["quarterly"][stmt] = df_qtr.to_dict(orient="records")

    insiders = get_insider_trades(clean_ticker, identity=identity, limit=25)
    dividends = get_dividends(clean_ticker, limit=20, identity=identity)
    shares = get_shares_outstanding(clean_ticker, limit=12, identity=identity)

    files_written: dict[str, str] = {}
    snapshots = {
        f"{clean_ticker}_company.json": profile,
        f"{clean_ticker}_financials.json": financials_payload,
        f"{clean_ticker}_insiders.json": insiders.to_dict(orient="records"),
        f"{clean_ticker}_dividends.json": dividends.to_dict(orient="records"),
        f"{clean_ticker}_shares.json": shares.to_dict(orient="records"),
    }
    for name, payload in snapshots.items():
        path = edgar_dir / name
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        files_written[name] = str(path)

    filing_paths: list[str] = []
    if save_filings:
        paths = fetch_company_filings(
            clean_ticker,
            identity=identity,
            years_10k=years,
            include_latest_10q=True,
            use_drive=True,
            investment_root=investment_root,
        )
        filing_paths = [str(p) for p in paths]

    return {
        "ticker": clean_ticker,
        "edgar_dir": str(edgar_dir),
        "snapshots": files_written,
        "filings": filing_paths,
    }


if __name__ == "__main__":
    # Quick smoke test for AAPL
    profile = get_company_profile("AAPL")
    print("Profile:", profile["name"], profile["cik"])
    df_norm = get_normalized_financials("AAPL", statement="income", periods=3)
    print("Normalized income shape:", df_norm.shape)
    df_facts = get_company_facts("AAPL", "Revenues", limit=5)
    print("Raw Revenues facts shape:", df_facts.shape)
    df_inc = get_financial_statements("AAPL", statement="income")
    print("As-reported income statement shape:", df_inc.shape)
    df_ins = get_insider_trades("AAPL", limit=3)
    print("Insider trades shape:", df_ins.shape)
    df_debt = get_footnote("AAPL", "debt")
    print("Debt footnote shape:", df_debt.shape)
