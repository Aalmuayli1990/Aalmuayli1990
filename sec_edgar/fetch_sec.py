"""Fast SEC EDGAR fetcher using edgartools (no API key required)."""

from pathlib import Path
from edgar import Company, set_identity


def fetch_company_filings(
    ticker: str,
    identity: str,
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

    filings_10k = company.get_filings(form="10-K").head(years_10k)
    for filing in filings_10k:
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


if __name__ == "__main__":
    files = fetch_company_filings(
        ticker="AAPL",
        identity="research@example.com",
        years_10k=1,
        include_latest_10q=False,
        out_dir=".",
    )
    for f in files:
        print(f"Saved: {f}")
