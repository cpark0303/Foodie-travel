# Foodie Travel Workspace Rules (Desktop <-> Laptop Sync)

This repository (`https://github.com/cpark0303/Foodie-travel.git`) is shared between the user's **Desktop PC** and **Travel Laptop** (used in Japan) and auto-deploys to **Cloudflare Pages** (`https://foodie-travel.pages.dev/`) from the `main` branch.

## Always-On Sync Rules
1. **Before starting any work or publishing**: Run `git pull --rebase origin main` (or `.\sync.ps1`) so the local folder matches the other PC and GitHub.
2. **After any post creation, edit, or site update**:
   - Rebuild locally with `scripts/build.py` (Python stdlib only) to verify zero errors.
   - Commit and push to `origin main` (or run `.\deploy.ps1`) so both **Cloudflare Pages** and the **other PC** immediately stay in sync.
3. **Inbox Publishing Workflow**:
   - When the user puts raw photos + `memo.txt` in `inbox/` and asks to publish, run `scripts/publish_inbox.py` (resizes to max width 1200px WebP quality 80%, moves to `static/images/posts/<slug>/`, creates `content/posts/<date>-<slug>.md`, archives raw originals to gitignored `inbox/_archive/`, rebuilds `dist/`), then commit and push to `origin main`.
4. **Privacy & Security**:
   - Never commit or publish private accommodation check-in links/PINs, exact room numbers, passenger full names, e-ticket numbers, or PNR booking codes to public blog posts.
