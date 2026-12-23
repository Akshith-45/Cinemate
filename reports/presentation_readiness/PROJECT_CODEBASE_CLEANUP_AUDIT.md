# RAID — Project Codebase Cleanup Audit & Execution Plan

**Date:** 2026-12-24
**Workspace Root:** `C:\Users\akshi\OneDrive\Documents\Movie Agent`
**RAID Repository:** `C:\Users\akshi\OneDrive\Documents\Movie Agent\CineMate` (`redesign/cinemate-ui-ux`)
**Status:** **PENDING EXPLICIT APPROVAL** (Read-Only Audit Complete)

---

## 1. Workspace & Repository Structure

- **Actual RAID Git Repository:** `C:\Users\akshi\OneDrive\Documents\Movie Agent\CineMate\`
  - `backend/` — Flask API, PyMongo models, services, worker, and `pytest` suite.
  - `frontend/` — React 19 + Vite 6 SPA, Vitest suite, `vercel.json`, `public/` (`favicon.svg`, `manifest.webmanifest`).
  - `docs/` — 7 operational & compliance documents.
  - `reports/` — QA audit, deployment, presentation readiness, and cleanup reports.
  - `research/recommendation_engine/` — Standalone LARP recommendation research project (**MUST PRESERVE**).
  - `Procfile`, `README.md`, `.gitignore`.
- **Parent Directory (`Movie Agent\`) Outside Git Repo:**
  - `.kilo\` — Empty/boilerplate Kilo agent config (`173` bytes total; see `KILO_CODE_USAGE_AUDIT.md`).
  - `.pytest_cache\` — Local pytest cache outside repo.

---

## 2. Dependency, Dead-Code & Asset Audit Results

| Area | Finding | Classification |
|---|---|---|
| **Frontend Source (`frontend/src/*.js, *.jsx`)** | **0** unimported application files; every page, component, hook, and API helper is actively referenced. | **MUST PRESERVE** |
| **Backend Source (`backend/app/**/*.py`)** | **0** unreferenced Python modules; every model, route, middleware, util, and service is referenced. | **MUST PRESERVE** |
| **Frontend Dependencies (`package.json`)** | 3 runtime deps (`react`, `react-dom`, `react-router-dom`) + 5 devDeps (`@testing-library/react`, `@vitejs/plugin-react`, `jsdom`, `vite`, `vitest`) — all actively used. | **MUST PRESERVE** |
| **Backend Dependencies (`requirements.txt`)** | All 14 packages (`Flask`, `Flask-CORS`, `pymongo`, `python-dotenv`, `google-auth`, `cryptography`, `requests`, `truststore`, `cloudinary`, `Pillow`, `gunicorn`, `waitress`, `pytest`, `mongomock`) are actively imported or used by `Procfile`/tests. | **MUST PRESERVE** |
| **Frontend Public Assets (`frontend/public/`)** | Only `favicon.svg` and `manifest.webmanifest` (both referenced in `index.html`). | **MUST PRESERVE** |
| **Stylesheet (`frontend/src/styles/global.css`)** | `8,077` lines total. Contains a large duplicated CSS section (`L211–4936` repeated at offset `+3141` through `L8077`, e.g. `.cm-nav-rail`, `.cm-composer-form`, `.cm-comm-tab`, `.cm-msg-bubble` defined 2–4 times). | **SAFE TO CONSOLIDATE** |
| **Project-level `.kilo` (`Movie Agent\.kilo\`)** | Contains only `.gitignore` (107 B) and `kilo.jsonc` (66 B, empty `mcp: {}`). Zero references in `CineMate`. | **SAFE TO REMOVE** |
| **Pytest Cache (`Movie Agent\.pytest_cache\`)** | Stray pytest cache at parent root outside `CineMate` (also `CineMate\.pytest_cache\` is gitignored). | **SAFE TO REMOVE** |
| **Test Suites (`backend/tests/`, `frontend/src/*.test.jsx`)** | Active regression tests protecting all RAID features. | **MUST PRESERVE** |
| **Standalone Research (`research/recommendation_engine/`)** | Independent LARP research project; zero production coupling. | **MUST PRESERVE** |
| **Docs & Reports (`docs/`, `reports/`)** | Operational docs, QA reports, and pre-audit manifests. | **MUST PRESERVE** |

---

## 3. Execution Plan A — Approved Codebase Cleanup (Phase 7)

*(To be executed only after explicit approval; zero database writes in this phase.)*

1. **Remove Confirmed Unnecessary Outside-Repo Artifacts:**
   - Remove `C:\Users\akshi\OneDrive\Documents\Movie Agent\.kilo` (`173` bytes).
   - Remove stray `C:\Users\akshi\OneDrive\Documents\Movie Agent\.pytest_cache`.
2. **Consolidate Duplicate CSS in `CineMate/frontend/src/styles/global.css`:**
   - Deduplicate the repeated ~3,141-line CSS block while preserving all Premium Cinematic typography (`Space Grotesk` / `Inter`), responsive breakpoints (`320px`–`1920px`), `.cm-nav-rail`, `.cm-composer-form`, and `.profile-tabs` fixes.
3. **Verification:**
   - Run full frontend test suite (`npm test -- --maxWorkers=2`), production build (`npm run build`), and backend test suite (`pytest`).
   - Visually verify key routes in the browser (`/` and `/messages`) to confirm zero CSS regressions.
4. **Rollback & Changelog:**
   - Document every change in `reports/presentation_readiness/PROJECT_CODEBASE_CLEANUP_CHANGELOG.md`.
   - CSS changes remain fully reversible via `git checkout -- frontend/src/styles/global.css` (prior to commit).

*(Execution Plans B & C for Production MongoDB Reset and Cloudinary Asset Cleanup are documented in `reports/presentation_readiness/PRODUCTION_CLEANUP_DELETION_MANIFEST.md` Sections 3–6.)*
