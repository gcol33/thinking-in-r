# Thinking in R — Development Notes

## Deployment

- Book hosted on **GitHub Pages** at `https://gillescolling.com/thinking-in-r/` as a project page under the user site `gcol33/gcol33.github.io` (which serves `gillescolling.com`). No CNAME / DNS record needed for the book — GH Pages routes project repos onto the user site's custom domain at `/<repo>/` automatically. Project Pages config has `cname` cleared so it doesn't redirect to a subdomain.
- **Netlify** still runs at `thinking-in-r.netlify.app` and only matters for the `/api/*` analytics functions. `analytics.html` calls them via absolute `https://thinking-in-r.netlify.app/api/*` URLs, so tracking works from any origin (including the GH Pages subpath).
- The Netlify site still publishes `docs/` as a side-effect of the existing `netlify.toml`, so `thinking-in-r.netlify.app` is a hidden mirror. Harmless. Could be removed later by stripping the `publish` line or pointing it at a stub directory.
- **Always re-render before pushing**: run `quarto render --to html` locally, then commit `docs/` along with source changes
- The `_date.lua` Lua filter auto-sets `date-modified` from the latest git commit
- Analytics: custom hit counter via Netlify Functions + Blobs
  - Dashboard: `thinking-in-r.netlify.app/api/dashboard`
  - Reset: `thinking-in-r.netlify.app/api/reset?key=reset-thinking-in-r-2026`

## Workflow

1. Edit `.qmd` source files
2. `quarto render --to html`
3. Commit source + `docs/`
4. Push to `main` — GitHub Pages auto-deploys

## PDF

- Render separately with `quarto render --to pdf` — never commit the PDF (it's sold separately)
- The PDF is the interior only. The cover is a separate file for KDP, `covers/cover1/kdp_cover_spread.pdf` (`covers/` is gitignored; check it with `check_cover.py`)
- Black-and-white interior for KDP: `./render-bw.sh`, written to `book/Thinking-in-R-BW.pdf`

## Checks

- Before every commit: `python check_book.py` (packages, code labels, spelling, em-dashes, references, rendered pages)
- Before the PDF is called ready: `python check_book.py --pdf <file>` (also ISBN, margins, PDF older than the source)
