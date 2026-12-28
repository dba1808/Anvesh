<a id="top"></a>

<div align="center">

<img src="docs/assets/anvesh_header.svg" alt="ANVESH — Research Intelligence Workspace" width="100%"/>

<img src="docs/assets/anvesh_hero_banner.jpg" alt="ANVESH Royal Academic Research Banner" width="100%"/>

<br/><br/>

[![Python](https://img.shields.io/badge/Python-3.12-0F1E36?style=for-the-badge&logo=python&logoColor=E8CB6E&labelColor=C9A227)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/Desktop-PySide6_Qt6-0F1E36?style=for-the-badge&logo=qt&logoColor=E8CB6E&labelColor=C9A227)](https://doc.qt.io/qtforpython-6/)
[![FAISS](https://img.shields.io/badge/Vector_Search-FAISS-0F1E36?style=for-the-badge&logoColor=E8CB6E&labelColor=C9A227)](https://github.com/facebookresearch/faiss)
[![SQLite FTS5](https://img.shields.io/badge/Keyword-SQLite_FTS5-0F1E36?style=for-the-badge&logo=sqlite&logoColor=E8CB6E&labelColor=C9A227)](https://www.sqlite.org/fts5.html)
[![Supabase](https://img.shields.io/badge/Cloud_%26_RLS-Supabase-0F1E36?style=for-the-badge&logo=supabase&logoColor=E8CB6E&labelColor=C9A227)](https://supabase.com/)
[![Tests](https://img.shields.io/badge/Automated_Tests-49_Passed-157347?style=for-the-badge&logo=pytest&logoColor=FFFFFF&labelColor=0F1E36)](#benchmarks)

<br/>

<p>
  <em>A sovereign, local-first desktop research workstation engineered for serious scholars,<br/>
  combining structure-aware PDF intelligence, hybrid FAISS + FTS5 deep retrieval, cross-encoder reranking,<br/>
  and multi-user Supabase cloud security with strict Row Level Security.</em>
</p>

<br/>

<p>
  <a href="#architecture"><kbd>&nbsp;Architecture&nbsp;</kbd></a>&nbsp;
  <a href="#capabilities"><kbd>&nbsp;Capabilities&nbsp;</kbd></a>&nbsp;
  <a href="#benchmarks"><kbd>&nbsp;Benchmarks&nbsp;</kbd></a>&nbsp;
  <a href="#quick-start"><kbd>&nbsp;Quick Start&nbsp;</kbd></a>&nbsp;
  <a href="#structure"><kbd>&nbsp;Structure&nbsp;</kbd></a>&nbsp;
  <a href="#status"><kbd>&nbsp;Status&nbsp;</kbd></a>
</p>

</div>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="architecture"></a>

<div align="center">
  <img src="docs/assets/workflow_pipeline.svg" alt="ANVESH Scholarly Intelligence Pipeline" width="100%"/>
</div>

<br/>

<p align="center"><img src="docs/readme/principles.svg" alt="Core principle: local-first, cloud-enabled" width="100%"/></p>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="capabilities"></a>

<p align="center"><img src="docs/readme/capabilities.svg" alt="ANVESH capabilities across five domains" width="100%"/></p>

<details>
<summary><b>Full technical detail</b></summary>
<br/>

**Academic Desktop UI**<br/>
White &amp; parchment surfaces, deep navy controls (<code>#0F1E36</code>), restrained academic gold accents (<code>#C9A227</code>), unified QSS design tokens, crisp SVG icon suite, reduced-motion accessibility toggle, animated <code>QSplitter</code> layouts, persistent panel sizes, and draggable multi-tab workspaces with context menus &amp; keyboard shortcuts (<kbd>Ctrl</kbd>+<kbd>W</kbd>, <kbd>Ctrl</kbd>+<kbd>Tab</kbd>).

**Library &amp; Reader**<br/>
Three-pane resizable Library (drag-and-drop papers directly onto Collections &amp; Research Corpora; external PDF/TXT/MD drop import) and three-pane Reader (Document Outline tree, text zoom/reset, copy selection, citation export, and gold-highlighted evidence navigation).

**Phase 4: Deep Retrieval**<br/>
Structure-aware chunking (550 target / 90 overlap tokens, sentence-boundary splitting, section/page/offset/version/bbox provenance), cached <code>all-MiniLM-L6-v2</code> embeddings (384d CPU/CUDA), atomic <code>FAISS IndexFlatIP + IndexIDMap2</code> persistence with sidecar metadata &amp; recovery, safe <code>SQLite FTS5</code> BM25 keyword search, offline <code>QueryAnalyzer</code> + <code>MultiQueryGenerator</code>, principled <strong>Reciprocal Rank Fusion (RRF, k=60)</strong>, local <code>cross-encoder/ms-marco-MiniLM-L-6-v2</code> reranking with heuristic fallback, and strict corpus/document scope isolation.

**Phase 4.5: Identity &amp; Isolation**<br/>
Supabase GoTrue email/password auth (registration, email verification, login, password reset, token refresh, offline preservation, logout revocation), <strong>Windows Credential Manager</strong> token storage via <code>keyring</code> (memory-only fail-safe; never plaintext), authoritative <code>AccountContext</code> with generation guards, physically isolated <code>data/profiles/&lt;USER_UUID&gt;/</code> workspaces, and explicit hash-verified legacy data migration.

**Cloud Storage, Sync &amp; RLS**<br/>
8 version-controlled SQL migrations under <code>supabase/migrations/</code> enforcing RLS on every <code>public.*</code> table, non-recursive <code>SECURITY DEFINER</code> sharing helpers, anti-ownership-hijack triggers, private <code>private-documents</code> storage bucket (<code>public = FALSE</code>, SHA-256 verified atomic transfers), idempotent <code>SyncQueue</code> with exponential backoff, conflict detection preserving remote revisions, and offline-first privacy toggles.

</details>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="benchmarks"></a>

<p align="center"><img src="docs/readme/benchmarks.svg" alt="Retrieval benchmarks and test results" width="100%"/></p>

<details>
<summary><b>Test coverage and full metrics table</b></summary>
<br/>

All figures below come directly from executed local test runs on <strong>Python 3.12.10 (CPU)</strong>.

### Automated Test Suite

**49 / 49 passing** across:

| | | |
|:--|:--|:--|
| Authentication | Keyring fail-safe storage | Physical account isolation |
| Legacy migration | Storage integrity | Sync queue &amp; conflict handling |
| Static SQL RLS verification | UI auth / switching | Phase 4 retrieval* |
| UI refinements | Document ingestion | |

<sub>* Includes real cached local models and non-destructive DB migration.</sub>

### Retrieval Evaluation

`tests/eval_phase4_retrieval.py` runs the real local models (`all-MiniLM-L6-v2` + `ms-marco-MiniLM-L-6-v2`) on an 8-document multi-domain academic corpus with 12 queries. Indexing: **8 chunks in 565 ms (14.2 chunks/s)**.

<div align="center">

| Retrieval Method | P@1 | R@5 | R@10 | MRR | MAP | nDCG@5 | Avg Latency |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Keyword (`SQLite FTS5 BM25`) | `0.917` | `1.000` | `1.000` | `0.958` | `0.958` | `0.969` | `4.9 ms` |
| Semantic (`all-MiniLM-L6-v2` + FAISS) | `1.000` | `1.000` | `1.000` | `1.000` | `1.000` | `1.000` | `37.0 ms` |
| Hybrid (`RRF k=60`) | `0.833` | `1.000` | `1.000` | `0.917` | `0.917` | `0.938` | `42.9 ms` |
| **Hybrid + Cross-Encoder** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | `197.4 ms` |

</div>

</details>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="quick-start"></a>

<p align="center"><img src="docs/readme/terminal.svg" alt="PowerShell quick start" width="100%"/></p>

<p align="center"><sub>Copy the commands from the block below.</sub></p>

```powershell
# 1. Install dependencies in virtual environment
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Configure environment (copy template — NEVER commit .env)
Copy-Item .env.example .env

# 3. Launch ANVESH Desktop
.\.venv\Scripts\python.exe main.py
```

<details>
<summary><b>Environment Variables (<code>.env</code>)</b></summary>
<br/>

```env
ANVESH_WORKSPACE_DIR=data

# Optional scholarly discovery politeness / API keys
OPENALEX_EMAIL=
CROSSREF_MAILTO=
SEMANTIC_SCHOLAR_API_KEY=

# Optional AI enrichment (kept strictly separate from Supabase)
OPENROUTER_API_KEY=
OPENROUTER_PRIMARY_MODEL=
OPENROUTER_FALLBACK_MODELS=

# Phase 4.5 Supabase (publishable key ONLY — never service_role in desktop clients)
SUPABASE_URL=
SUPABASE_PUBLISHABLE_KEY=
SUPABASE_DOCUMENTS_BUCKET=private-documents
```

</details>

<details>
<summary><b>Running Tests &amp; Evaluation</b></summary>
<br/>

```powershell
# Full Phase 4 + Phase 4.5 + UI test suite
.\.venv\Scripts\python.exe -m pytest tests/test_authentication.py tests/test_account_isolation_and_migration.py tests/test_cloud_sync_and_storage.py tests/test_supabase_migrations_static.py tests/test_ui_auth.py tests/test_phase4_retrieval_comprehensive.py tests/test_phase4_phase5_e2e.py tests/test_ui_refinements.py tests/test_ui_tab_workspace.py tests/test_main_window.py tests/test_document_service.py tests/test_page_aware_storage.py -v

# Standalone retrieval quality benchmark
.\.venv\Scripts\python.exe tests/eval_phase4_retrieval.py
```

</details>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="structure"></a>

<p align="center"><img src="docs/readme/structure.svg" alt="Repository structure" width="100%"/></p>

<details>
<summary><b>Copyable project tree</b></summary>
<br/>

```text
├── anvesh/
│   ├── main.py                      # Application entry point & crash guard
│   └── app/
│       ├── auth/                    # AuthManager, SessionManager (keyring), AccountContext
│       ├── config/                  # Settings & isolated per-account workspace paths
│       ├── database/                # SQLAlchemy session, migrations, AccountDatabaseManager
│       ├── ingestion/               # PDF/text ingestion, metadata fusion, auto-indexing
│       ├── models/                  # Document, Retrieval, Project, RAG & Sync ORM models
│       ├── repositories/            # Data access layer
│       ├── services/
│       │   ├── ai/                  # OpenRouter client & multimodal helpers
│       │   ├── cloud/               # SupabaseClient, Storage, Metadata, SyncQueue, SyncService
│       │   ├── documents/           # Layout, section, figure, table, equation, OCR detectors
│       │   ├── research/            # OpenAlex, Crossref, S2, Scopus, CorpusService, QueryExpander
│       │   └── retrieval/           # Chunking, Embeddings, FAISS, FTS5, Hybrid RRF, Reranker
│       └── ui/
│           ├── animations/          # Centralized AnimationManager (reduced-motion aware)
│           ├── auth/                # Native Login / Register / Password Reset dialog
│           ├── components/          # Shared widgets, toast, corpus manager, dialogs
│           ├── pages/               # Home, Discover, Library, Reader, Search, AI, Gap, Settings
│           ├── styles/              # Royal navy/white/gold QSS theme & SVG icon suite
│           └── workspace/           # Draggable multi-tab bar & WorkspaceManager
├── docs/assets/                     # Animated royal SVG headers, dividers, pipeline & banner
├── supabase/
│   ├── config.toml                  # Local Supabase CLI configuration
│   └── migrations/                  # 8 reproducible SQL migrations (RLS + private Storage)
└── tests/                           # Unit, integration, isolation, sync, UI & eval suites
```

</details>

<br/>
<img src="docs/assets/royal_divider.svg" alt="" width="100%"/>
<br/>

<a id="status"></a>

<h2 align="center">Current Status</h2>

- [x] **Completed and verified locally:** UI/UX refinement, Phase 4 Deep Retrieval Infrastructure, Phase 4.5 Auth/Keyring/Isolation/Migrations/Cloud Sync code, and all 49 local automated tests.
- [ ] **Pending live deployment:** Applying the 8 SQL migrations in `supabase/migrations/` to your Supabase project and running live two-user remote RLS & Storage verification.

> [!IMPORTANT]
> **Security Posture:** No secrets, `.env` files, user PDFs, SQLite databases, FAISS indexes, or profile caches are ever tracked in Git. The desktop application only ever uses the Supabase **publishable key** alongside authenticated user JWTs. All database and storage authorization is enforced server-side via PostgreSQL Row Level Security.

<br/>
<div align="center">
  <img src="docs/assets/royal_footer.svg" alt="Made by Debayudh Bhattacharya" width="100%"/>
  <br/><br/>
  <a href="#top"><kbd>&nbsp;Return to the Top&nbsp;</kbd></a>
</div>
