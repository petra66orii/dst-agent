# Vendored copy

Source: https://github.com/Jakeschincariol/trader-skill
Commit: `5189e79` (2026-10-14), MIT licence (see `LICENSE`).

Reviewed before vendoring (2026-12-06):

- Python standard library only, no third-party packages.
- Network calls go only to public data sources: SEC EDGAR, OpenFIGI,
  the US House Clerk disclosures site, Yahoo Finance RSS/chart and Stooq.
- No hooks, no auto-installed MCP servers. `trader-broker` documents the
  official Alpaca MCP server, paper trading by default, keys never in chat.
- Only local program call: `pdftotext` (trader-pelosi) to read House PDFs.

Removed from the upstream copy: `tests/` (large fixtures) and
`.claude-plugin/marketplace.json` (the repo-root marketplace lists this plugin).

To update: re-run the review above on the new upstream commit before copying it in.
