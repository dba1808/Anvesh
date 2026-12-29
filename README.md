<a id="top"></a>

<div align="center">

<img src="docs/assets/drishti_header.svg" alt="DRISHTI — Research Intelligence Workspace" width="100%"/>

<img src="docs/assets/drishti_hero_3d.svg" alt="DRISHTI 3D Optical Aperture Emblem" width="100%"/>

<br/><br/>

[![Version](https://img.shields.io/badge/DRISHTI-v0.5.0-0B1320?style=flat-square&labelColor=C9A227)](#status)
[![Python](https://img.shields.io/badge/Python-3.12-0B1320?style=flat-square&logo=python&logoColor=F1D98A&labelColor=13223B)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/PySide6-Qt_6-0B1320?style=flat-square&logo=qt&logoColor=F1D98A&labelColor=13223B)](https://doc.qt.io/qtforpython-6/)
[![FAISS](https://img.shields.io/badge/Vector-FAISS-0B1320?style=flat-square&labelColor=13223B)](https://github.com/facebookresearch/faiss)
[![FTS5](https://img.shields.io/badge/Keyword-SQLite_FTS5-0B1320?style=flat-square&logo=sqlite&logoColor=F1D98A&labelColor=13223B)](https://www.sqlite.org/fts5.html)
[![Supabase](https://img.shields.io/badge/Cloud-Supabase_RLS-0B1320?style=flat-square&logo=supabase&logoColor=F1D98A&labelColor=13223B)](https://supabase.com/)
[![Tests](https://img.shields.io/badge/Tests-55_Passed-157347?style=flat-square&labelColor=0B1320)](#verification)

<br/>

<p>
  <strong>Discover Beyond the Literature.</strong><br/>
  <sub>A local-first native desktop research workstation engineered for deep retrieval,<br/>
  evidence-grounded synthesis, and isolated multi-user security.</sub>
</p>

<br/>

<sub>
  <a href="#preview"><strong>PREVIEW</strong></a> &nbsp;·&nbsp;
  <a href="#architecture"><strong>ARCHITECTURE</strong></a> &nbsp;·&nbsp;
  <a href="#capabilities"><strong>CAPABILITIES</strong></a> &nbsp;·&nbsp;
  <a href="#verification"><strong>BENCHMARKS</strong></a> &nbsp;·&nbsp;
  <a href="#quick-start"><strong>QUICK START</strong></a> &nbsp;·&nbsp;
  <a href="#structure"><strong>STRUCTURE</strong></a>
</sub>

</div>

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="preview"></a>

<h3 align="center">INTERFACE &nbsp;·&nbsp; LIGHT &amp; DARK THEMES</h3>

<table align="center" width="100%">
<tr>
  <td width="50%" align="center">
    <img src="docs/assets/screenshots/home_light.png" alt="DRISHTI Home — Light Theme" width="100%"/>
    <br/><sub><b>Home Workspace</b> · Light Theme</sub>
  </td>
  <td width="50%" align="center">
    <img src="docs/assets/screenshots/settings_overview_light.png" alt="DRISHTI Settings Overview — Light Theme" width="100%"/>
    <br/><sub><b>14-Section Control Centre</b> · Live Telemetry</sub>
  </td>
</tr>
<tr>
  <td width="50%" align="center">
    <img src="docs/assets/screenshots/settings_appearance_dark.png" alt="DRISHTI Appearance — Dark Theme" width="100%"/>
    <br/><sub><b>Appearance &amp; Theme</b> · Live Obsidian Dark Mode</sub>
  </td>
  <td width="50%" align="center">
    <img src="docs/assets/screenshots/settings_about_dark.png" alt="About DRISHTI — Dark Theme" width="100%"/>
    <br/><sub><b>About DRISHTI</b> · Brand Identity</sub>
  </td>
</tr>
</table>

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="architecture"></a>

<h3 align="center">ARCHITECTURE &nbsp;·&nbsp; LOCAL-FIRST, CLOUD-ENABLED</h3>

<div align="center">
  <img src="docs/assets/drishti_pipeline.svg" alt="DRISHTI Architecture Pipeline" width="100%"/>
</div>

<br/>

| Always Local | Cloud Enabled | Indexes Stay Home |
|:---|:---|:---|
| Extraction, chunking, embeddings, **FAISS**, and **SQLite FTS5** always execute locally and work **100% offline**. | **Supabase** adds multi-user auth, physically isolated workspaces, **Row Level Security**, private storage, and background sync. | Dense vectors and FAISS indexes are **never** uploaded to PostgreSQL. Each device builds its own verified index locally. |

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="capabilities"></a>

<h3 align="center">CAPABILITIES</h3>

| Domain | Highlights |
|:--|:--|
| **Design System & Control Centre** | Dual **Light / Dark / System** themes (`#0F1E36` navy · `#C9A227` brushed gold · `#0B1320` obsidian), adjustable density & typography, geometric optical-aperture brand mark, **14-section searchable Settings Control Centre** with lazy loading, live telemetry, SHA-256 verified zip backups, JSON/CSV/BibTeX export, SQLite integrity checks, connectivity probes, and reduced-motion accessibility. |
| **Library & Multi-Tab Reader** | Three-pane resizable **Library** (drag-and-drop into Collections & Corpora, external PDF/TXT/MD drop import), three-pane **Reader** (Outline tree, zoom/reset, citation formatting, gold-highlighted evidence jump), and draggable multi-tab workspace with context menus & shortcuts (<kbd>Ctrl</kbd>+<kbd>W</kbd>, <kbd>Ctrl</kbd>+<kbd>Tab</kbd>). |
| **Phase 4 · Deep Retrieval** | Structure-aware chunking (`550` target / `90` overlap tokens with section/page/offset provenance), cached `all-MiniLM-L6-v2` embeddings (CPU/CUDA), atomic **FAISS** `IndexFlatIP + IndexIDMap2` store with recovery, safe **SQLite FTS5** BM25 search, offline `QueryAnalyzer` + `MultiQueryGenerator`, **Reciprocal Rank Fusion (`k=60`)**, and local `cross-encoder/ms-marco-MiniLM-L-6-v2` reranking with strict corpus scoping. |
| **Phase 4.5 · Identity & Isolation** | Supabase GoTrue auth (sign up, verify, login, password reset, refresh, offline preservation, logout), **Windows Credential Manager** session storage via `keyring` (never plaintext), generation-guarded `AccountContext`, physically isolated `data/profiles/<USER_UUID>/` workspaces, and explicit hash-verified legacy data migration. |
| **Private Storage, Sync & RLS** | 8 version-controlled SQL migrations enforcing PostgreSQL **Row Level Security** on every `public.*` table, non-recursive `SECURITY DEFINER` sharing helpers, anti-ownership-hijack triggers, private `private-documents` bucket (`public = FALSE`, SHA-256 verified transfers), idempotent `SyncQueue` with exponential backoff, and conflict-safe revision handling. |

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="verification"></a>

<h3 align="center">VERIFICATION &nbsp;·&nbsp; BENCHMARKS</h3>

Measured locally on **Python 3.12.10 (CPU)**: **55 / 55 targeted tests passing** across branding, 14-section Settings, live theming, authentication, physical account isolation, cloud sync, static SQL RLS policy audits, Phase 4 retrieval, and UI refinements.

#### Retrieval Evaluation (`tests/eval_phase4_retrieval.py`)

8-document multi-domain academic corpus, 12 queries using local `all-MiniLM-L6-v2` + `ms-marco-MiniLM-L-6-v2`.

| Retrieval Method | P@1 | R@5 | R@10 | MRR | MAP | nDCG@5 | Avg Latency |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Keyword (`SQLite FTS5 BM25`) | `0.917` | `1.000` | `1.000` | `0.958` | `0.958` | `0.969` | `4.9 ms` |
| Semantic (`all-MiniLM-L6-v2` + FAISS) | `1.000` | `1.000` | `1.000` | `1.000` | `1.000` | `1.000` | `37.0 ms` |
| Hybrid (`RRF k=60`) | `0.833` | `1.000` | `1.000` | `0.917` | `0.917` | `0.938` | `42.9 ms` |
| **Hybrid + Cross-Encoder** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | `197.4 ms` |

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="quick-start"></a>

<h3 align="center">QUICK START &nbsp;·&nbsp; WINDOWS / POWERSHELL</h3>

```powershell
# 1. Install dependencies
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Configure local environment (never commit .env)
Copy-Item .env.example .env

# 3. Launch DRISHTI Desktop
.\.venv\Scripts\python.exe main.py
```

<details>
<summary><b>Environment Configuration (<code>.env</code>)</b></summary>
<br/>

```env
# Optional scholarly discovery credentials
OPENALEX_EMAIL=
CROSSREF_MAILTO=
SEMANTIC_SCHOLAR_API_KEY=

# Optional AI enrichment (kept strictly separate from Supabase)
OPENROUTER_API_KEY=
OPENROUTER_PRIMARY_MODEL=
OPENROUTER_FALLBACK_MODELS=

# Supabase (publishable key ONLY — never place service_role in desktop clients)
SUPABASE_URL=
SUPABASE_PUBLISHABLE_KEY=
SUPABASE_DOCUMENTS_BUCKET=private-documents
```

</details>

<details>
<summary><b>Run Test Suite &amp; Retrieval Benchmark</b></summary>
<br/>

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_drishti_branding_and_settings.py tests/test_authentication.py tests/test_account_isolation_and_migration.py tests/test_cloud_sync_and_storage.py tests/test_supabase_migrations_static.py tests/test_ui_auth.py tests/test_phase4_retrieval_comprehensive.py tests/test_phase4_phase5_e2e.py tests/test_ui_refinements.py tests/test_ui_tab_workspace.py tests/test_main_window.py tests/test_document_service.py tests/test_page_aware_storage.py -v

.\.venv\Scripts\python.exe tests/eval_phase4_retrieval.py
```

</details>

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="structure"></a>

<h3 align="center">REPOSITORY STRUCTURE</h3>

```text
├── anvesh/                       # Core Python package (preserved for backward compatibility)
│   ├── main.py                   # Entry point & crash guard
│   └── app/
│       ├── auth/                 # AuthManager, SessionManager (keyring), AccountContext
│       ├── config/               # Settings & isolated per-account paths
│       ├── database/             # SQLAlchemy session, migrations, AccountDatabaseManager
│       ├── ingestion/            # PDF/text ingestion, metadata fusion, auto-indexing
│       ├── models/               # Document, Retrieval, Project, RAG & Sync ORM models
│       ├── services/
│       │   ├── ai/               # OpenRouter client & helpers
│       │   ├── cloud/            # SupabaseClient, Storage, Metadata, SyncQueue, SyncService
│       │   ├── documents/        # Structure, figure, table, equation & OCR detectors
│       │   ├── research/         # OpenAlex, Crossref, S2, Scopus, CorpusService
│       │   └── retrieval/        # Chunking, Embeddings, FAISS, FTS5, Hybrid RRF, Reranker
│       └── ui/
│           ├── animations/       # Centralized AnimationManager (reduced-motion aware)
│           ├── auth/             # Native DRISHTI Sign In / Register / Reset dialog
│           ├── pages/            # Home, Discover, Library, Reader, Search, AI, Gap, Settings
│           ├── settings/         # 14-section Control Centre (schema, repo, controller, UI)
│           ├── styles/           # brand.py (optical emblem), theme.py (Light/Dark), icons.py
│           └── workspace/        # Draggable multi-tab bar & WorkspaceManager
├── docs/assets/                  # DRISHTI SVGs, 3D aperture emblem & desktop screenshots
├── supabase/migrations/          # 8 reproducible SQL migrations (RLS + private Storage)
└── tests/                        # Branding, Settings, Auth, Sync, Retrieval, UI & Eval suites
```

<br/>
<img src="docs/assets/drishti_divider.svg" alt="" width="100%"/>
<br/>

<a id="status"></a>

<h3 align="center">STATUS &amp; SECURITY</h3>

- [x] **DRISHTI identity, Light/Dark/System themes &amp; 14-section Settings Control Centre** — verified locally with **55/55** targeted tests passing.
- [x] **Phase 4 Deep Retrieval &amp; Phase 4.5 Auth/Isolation/Sync** — complete locally with non-destructive migrations and static SQL RLS verification.
- [ ] **Remote Supabase deployment** — apply the 8 SQL migrations in `supabase/migrations/` to enable live remote tables, RLS, and private Storage.

> [!IMPORTANT]
> **Backward Compatibility:** Internal Python package imports (`anvesh.*`) and local database filenames (`anvesh.sqlite3`, `anvesh.log`) are intentionally preserved so existing libraries, embeddings, and user data remain seamlessly intact. No `.env` files, credentials, PDFs, databases, or vector indexes are ever tracked in Git.

<br/>
<div align="center">
  <img src="docs/assets/drishti_footer.svg" alt="Designed & Engineered by Debayudh Bhattacharya" width="100%"/>
  <br/><br/>
  <sub><a href="#top"><strong>↑ Back to Top</strong></a></sub>
</div>
