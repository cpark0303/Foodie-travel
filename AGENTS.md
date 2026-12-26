# Foodie Travel Workspace Rules (Desktop <-> Laptop Automatic Sync & Deploy)

This repository (`https://github.com/cpark0303/Foodie-travel.git`) is shared between the user's **Desktop PC** and **Travel Laptop** (used in Japan) and auto-deploys to **Cloudflare Pages** (`https://foodie-travel.pages.dev/`) from the `main` branch.

## Zero-Effort Automatic Sync & Deploy Policy
The user does **NOT** want to manually say "sync" or "deploy", nor manually run PowerShell scripts. On **both Desktop and Laptop**, ALWAYS perform sync and deploy automatically:

1. **Auto-Sync Before Any Task**:
   - At the start of any request involving reading, editing, adding, or publishing blog content, **automatically run `git pull --rebase origin main`** first so the local folder is 100% synced with the other PC and GitHub.
2. **Auto-Publish Inbox When Present**:
   - Whenever the user asks to publish photos/memos (or mentions putting photos in `inbox/`), automatically run `scripts/publish_inbox.py` (supports both date-based subfolders like `inbox/2026-12-31-장소명/` and root files; converts photos to max width 1200px WebP quality 80%, generates Markdown posts, archives originals to gitignored `inbox/_archive/`, and rebuilds `dist/`).
3. **Auto-Build, Commit & Deploy After Any Change**:
   - After creating or editing any post, image, or site file, **automatically**:
     1. Run `scripts/build.py` (Python stdlib only) to verify zero build errors.
     2. Stage, commit with a clear message, and **`git push origin main`** so **Cloudflare Pages** immediately publishes the update AND the **other PC** stays in sync.
   - Report the live URL (`https://foodie-travel.pages.dev/...`) directly in the reply.
4. **Privacy & Security**:
   - Never commit or publish private accommodation check-in links/PINs, exact room numbers, passenger full names, e-ticket numbers, or PNR booking codes to public blog posts.
