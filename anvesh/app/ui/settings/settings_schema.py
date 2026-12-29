"""Typed, validated, searchable schema for the DRISHTI Settings Control Centre."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


@dataclass(frozen=True)
class SettingSpec:
    key: str
    section: str
    label: str
    description: str
    value_type: str  # "bool" | "int" | "float" | "str" | "choice" | "path"
    default: Any
    choices: Tuple[str, ...] = ()
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    keywords: Tuple[str, ...] = field(default_factory=tuple)

    def validate(self, value: Any) -> Tuple[bool, Any, str]:
        """Validate & coerce `value`. Returns (ok, coerced_value, error_message)."""
        try:
            if self.value_type == "bool":
                if isinstance(value, bool):
                    return True, value, ""
                if isinstance(value, str):
                    return True, value.strip().lower() in ("1", "true", "yes", "on"), ""
                return True, bool(value), ""

            if self.value_type == "int":
                coerced = int(value)
                if self.min_val is not None and coerced < int(self.min_val):
                    return False, self.default, f"{self.label} must be >= {int(self.min_val)}."
                if self.max_val is not None and coerced > int(self.max_val):
                    return False, self.default, f"{self.label} must be <= {int(self.max_val)}."
                return True, coerced, ""

            if self.value_type == "float":
                coerced = float(value)
                if self.min_val is not None and coerced < float(self.min_val):
                    return False, self.default, f"{self.label} must be >= {self.min_val}."
                if self.max_val is not None and coerced > float(self.max_val):
                    return False, self.default, f"{self.label} must be <= {self.max_val}."
                return True, coerced, ""

            if self.value_type == "choice":
                sval = str(value).strip()
                if self.choices and sval not in self.choices:
                    return False, self.default, f"{self.label} must be one of: {', '.join(self.choices)}."
                return True, sval, ""

            return True, str(value), ""
        except (TypeError, ValueError):
            return False, self.default, f"Invalid value for {self.label}."


@dataclass(frozen=True)
class SectionSpec:
    id: str
    title: str
    icon: str
    subtitle: str


SECTIONS: Tuple[SectionSpec, ...] = (
    SectionSpec("overview", "Overview", "overview", "Workspace health, account status & quick summary"),
    SectionSpec("account", "Account & Security", "shield", "Identity, authentication & session safety"),
    SectionSpec("sync", "Cloud Sync & Privacy", "cloud", "Supabase backup, privacy toggles & sharing rules"),
    SectionSpec("workspace", "Workspace & Storage", "folder", "Directories, disk usage & index rebuild"),
    SectionSpec("discovery", "Research & Discovery", "discover", "Scholarly API sources, ranking & filters"),
    SectionSpec("ai", "AI Providers & Models", "sparkles", "OpenRouter, local Ollama & model parameters"),
    SectionSpec("retrieval", "Retrieval & RAG", "database", "Chunking, embeddings, FAISS, FTS5 & reranking"),
    SectionSpec("reading", "Reading & Documents", "reader", "Zoom, layout, OCR & automatic indexing"),
    SectionSpec("appearance", "Appearance & Theme", "palette", "Light/dark mode, gold accent, density & motion"),
    SectionSpec("notifications", "Notifications", "bell", "Toasts, completion alerts & quiet hours"),
    SectionSpec("performance", "Performance & Resources", "cpu", "Memory, CPU, concurrency & batch tuning"),
    SectionSpec("data", "Data & Backup", "archive", "Export library, local backups & integrity"),
    SectionSpec("diagnostics", "Advanced & Diagnostics", "terminal", "Logs, health checks & live connectivity tests"),
    SectionSpec("about", "About DRISHTI", "info", "Version, credits, privacy & repository"),
)


SETTINGS_SPECS: Tuple[SettingSpec, ...] = (
    # Cloud Sync & Privacy
    SettingSpec("sync/auto_sync", "sync", "Automatic cloud synchronization", "Automatically enqueue & sync updates when signed in online.", "bool", False, keywords=("sync", "cloud", "auto", "supabase")),
    SettingSpec("sync/interval_minutes", "sync", "Sync frequency (minutes)", "Interval between background synchronization cycles.", "int", 15, min_val=5, max_val=240, keywords=("sync", "interval", "frequency")),
    SettingSpec("sync/cloud_backup", "sync", "Cloud document backup", "Upload original PDFs to private Supabase Storage.", "bool", True, keywords=("backup", "storage", "upload", "privacy")),
    SettingSpec("sync/search_history", "sync", "Sync search history", "Synchronize personal search queries across devices.", "bool", False, keywords=("history", "privacy", "search")),
    SettingSpec("sync/workspace_meta", "sync", "Sync notes & projects", "Synchronize personal notes, annotations & project metadata.", "bool", True, keywords=("notes", "projects", "metadata")),

    # Workspace & Storage
    SettingSpec("workspace/default_import_dir", "workspace", "Default import directory", "Initial directory opened when importing documents.", "path", "", keywords=("import", "folder", "pdf")),
    SettingSpec("workspace/export_dir", "workspace", "Default export directory", "Target folder for exported citations, reviews & reports.", "path", "", keywords=("export", "folder", "bibtex")),
    SettingSpec("workspace/backup_dir", "workspace", "Backup location", "Folder where validated local DRISHTI backups are stored.", "path", "", keywords=("backup", "archive", "folder")),
    SettingSpec("workspace/auto_backup", "workspace", "Automatic local backup", "Create a weekly local backup snapshot automatically.", "bool", False, keywords=("backup", "auto")),

    # Research & Discovery
    SettingSpec("discovery/enable_openalex", "discovery", "Enable OpenAlex", "Include OpenAlex scholarly graph in paper discovery.", "bool", True, keywords=("openalex", "source", "api")),
    SettingSpec("discovery/enable_crossref", "discovery", "Enable Crossref", "Include Crossref DOI metadata registry.", "bool", True, keywords=("crossref", "doi", "api")),
    SettingSpec("discovery/enable_s2", "discovery", "Enable Semantic Scholar", "Include Semantic Scholar citation and abstract API.", "bool", True, keywords=("semantic scholar", "s2", "api")),
    SettingSpec("discovery/enable_scopus", "discovery", "Enable Scopus", "Use Elsevier Scopus verification when API key is configured.", "bool", False, keywords=("scopus", "elsevier", "api")),
    SettingSpec("discovery/default_results", "discovery", "Default result count", "Number of results requested per scholarly source.", "int", 25, min_val=5, max_val=100, keywords=("results", "limit", "count")),
    SettingSpec("discovery/max_results", "discovery", "Maximum result count", "Upper cap on merged discovery results.", "int", 100, min_val=10, max_val=300, keywords=("max", "results", "limit")),
    SettingSpec("discovery/min_relevance", "discovery", "Minimum relevance threshold", "Filter out discovery candidates below this percentage.", "int", 50, min_val=0, max_val=95, keywords=("relevance", "threshold", "filter")),
    SettingSpec("discovery/default_sort", "discovery", "Default sorting", "Order discovery results by relevance, date, or citations.", "choice", "Relevance", choices=("Relevance", "Newest First", "Most Cited"), keywords=("sort", "citation", "year")),
    SettingSpec("discovery/query_expansion", "discovery", "Query expansion", "Automatically expand abbreviations and technical synonyms.", "bool", True, keywords=("expansion", "synonym", "abbreviation")),
    SettingSpec("discovery/dedup", "discovery", "Duplicate paper detection", "Deduplicate matching DOIs and near-identical titles.", "bool", True, keywords=("duplicate", "dedup", "doi")),
    SettingSpec("discovery/open_access_only", "discovery", "Prefer Open Access", "Default discovery filter to Open Access sources.", "bool", False, keywords=("open access", "oa", "pdf")),
    SettingSpec("discovery/timeout_seconds", "discovery", "Search timeout (seconds)", "HTTP timeout per scholarly provider request.", "int", 20, min_val=5, max_val=90, keywords=("timeout", "network")),
    SettingSpec("discovery/retries", "discovery", "Request retries", "Maximum retries on transient network errors.", "int", 2, min_val=0, max_val=5, keywords=("retry", "network")),

    # AI Providers & Models
    SettingSpec("ai/provider", "ai", "Active AI provider", "Select the provider used for optional AI enrichment and synthesis.", "choice", "OpenRouter", choices=("OpenRouter", "Ollama (Local)", "Disabled (Offline Only)"), keywords=("provider", "openrouter", "ollama", "llm")),
    SettingSpec("ai/default_model", "ai", "Default model", "Primary model identifier for AI requests.", "str", "google/gemini-2.0-flash-001", keywords=("model", "gemini", "llama", "claude")),
    SettingSpec("ai/fallback_model", "ai", "Fallback model", "Fallback model used if primary fails.", "str", "meta-llama/llama-3.3-70b-instruct", keywords=("fallback", "model")),
    SettingSpec("ai/ollama_url", "ai", "Local Ollama endpoint", "Base URL for locally running Ollama instance.", "str", "http://localhost:11434", keywords=("ollama", "local", "endpoint")),
    SettingSpec("ai/ollama_model", "ai", "Local Ollama model", "Model tag served by local Ollama.", "str", "llama3.2", keywords=("ollama", "local", "model")),
    SettingSpec("ai/temperature", "ai", "Temperature", "Sampling temperature (lower = more deterministic).", "float", 0.2, min_val=0.0, max_val=1.5, keywords=("temperature", "creativity")),
    SettingSpec("ai/max_tokens", "ai", "Max output tokens", "Maximum tokens generated per AI response.", "int", 1024, min_val=128, max_val=8192, keywords=("tokens", "length", "output")),
    SettingSpec("ai/timeout_seconds", "ai", "Request timeout (seconds)", "Timeout for AI provider completions.", "int", 35, min_val=5, max_val=180, keywords=("timeout", "ai")),
    SettingSpec("ai/retries", "ai", "Retry attempts", "Automatic retries on transient AI request failures.", "int", 2, min_val=0, max_val=5, keywords=("retry", "ai")),
    SettingSpec("ai/streaming", "ai", "Prefer streaming responses", "Stream partial outputs where supported.", "bool", True, keywords=("stream", "streaming")),

    # Retrieval & RAG (connected directly to Phase 4 engine!)
    SettingSpec("retrieval/chunk_target_tokens", "retrieval", "Target chunk size (tokens)", "Structure-aware chunk target token count (requires reindex).", "int", 550, min_val=150, max_val=1500, keywords=("chunk", "tokens", "size")),
    SettingSpec("retrieval/chunk_overlap_tokens", "retrieval", "Chunk overlap (tokens)", "Overlap tokens preserved across split boundaries.", "int", 90, min_val=0, max_val=400, keywords=("chunk", "overlap")),
    SettingSpec("retrieval/structure_aware", "retrieval", "Structure-aware chunking", "Respect headings, paragraphs, tables & captions.", "bool", True, keywords=("chunk", "structure", "headings")),
    SettingSpec("retrieval/embedding_model", "retrieval", "Embedding model", "Local sentence-transformers model (changing requires full rebuild).", "choice", "sentence-transformers/all-MiniLM-L6-v2", choices=("sentence-transformers/all-MiniLM-L6-v2", "hashing-projection-v1"), keywords=("embedding", "minilm", "model")),
    SettingSpec("retrieval/embedding_batch_size", "retrieval", "Embedding batch size", "Number of chunks encoded per batch on CPU/GPU.", "int", 32, min_val=4, max_val=256, keywords=("batch", "embedding", "cpu")),
    SettingSpec("retrieval/default_method", "retrieval", "Default retrieval method", "Default mode in Search Evidence.", "choice", "Hybrid (RRF)", choices=("Hybrid (RRF)", "Semantic (FAISS)", "Keyword (FTS5)"), keywords=("hybrid", "semantic", "keyword", "faiss", "fts5")),
    SettingSpec("retrieval/rrf_k", "retrieval", "RRF fusion constant (k)", "Reciprocal Rank Fusion constant Σ 1/(k + rank).", "int", 60, min_val=10, max_val=200, keywords=("rrf", "fusion", "rank")),
    SettingSpec("retrieval/default_top_k", "retrieval", "Default result count", "Number of evidence snippets returned by default.", "int", 15, min_val=3, max_val=50, keywords=("top_k", "results", "evidence")),
    SettingSpec("retrieval/enable_reranker", "retrieval", "Enable cross-encoder reranking", "Rerank hybrid candidates using local cross-encoder.", "bool", True, keywords=("rerank", "cross-encoder", "ms-marco")),
    SettingSpec("retrieval/reranker_model", "retrieval", "Reranker model", "Local cross-encoder model identifier.", "str", "cross-encoder/ms-marco-MiniLM-L-6-v2", keywords=("rerank", "model")),
    SettingSpec("retrieval/diversity", "retrieval", "Evidence diversity balancing", "Prevent a single paper from dominating multi-paper results.", "bool", True, keywords=("diversity", "balance")),
    SettingSpec("retrieval/evidence_only", "retrieval", "Evidence-only RAG answers", "Refuse unsupported claims lacking retrieved evidence.", "bool", True, keywords=("rag", "grounded", "evidence", "citation")),
    SettingSpec("retrieval/show_citations", "retrieval", "Show inline citations", "Display bracketed source citations linked to pages.", "bool", True, keywords=("citation", "source", "rag")),

    # Reading & Documents
    SettingSpec("reading/default_zoom_pct", "reading", "Default reader zoom (%)", "Initial text scale when opening documents.", "int", 100, min_val=75, max_val=180, keywords=("zoom", "font", "reader")),
    SettingSpec("reading/layout", "reading", "Default page layout", "Reader scroll layout preference.", "choice", "Continuous", choices=("Continuous", "Single Page"), keywords=("layout", "scroll", "page")),
    SettingSpec("reading/show_outline", "reading", "Show document outline by default", "Open the left outline sidebar when reading.", "bool", True, keywords=("outline", "toc", "sidebar")),
    SettingSpec("reading/show_details", "reading", "Show details panel by default", "Open the right evidence & details sidebar when reading.", "bool", True, keywords=("details", "metadata", "sidebar")),
    SettingSpec("reading/auto_index", "reading", "Automatic background indexing", "Automatically chunk, embed & index newly imported papers.", "bool", True, keywords=("auto", "index", "import")),
    SettingSpec("reading/highlight_color", "reading", "Evidence highlight color", "Accent tint used when jumping to evidence in Reader.", "choice", "Academic Gold", choices=("Academic Gold", "Soft Navy", "Warm Amber"), keywords=("highlight", "color", "reader")),
    SettingSpec("reading/ocr_enabled", "reading", "Enable OCR fallback", "Attempt Tesseract OCR on scanned image PDFs when installed.", "bool", False, keywords=("ocr", "tesseract", "scanned")),

    # Appearance & Personalization (LIVE!)
    SettingSpec("appearance/theme", "appearance", "Theme", "Switch between DRISHTI Light, Dark, or System appearance.", "choice", "Light", choices=("Light", "Dark", "System"), keywords=("theme", "dark", "light", "mode")),
    SettingSpec("appearance/gold_intensity", "appearance", "Gold accent intensity", "Control warmth/prominence of DRISHTI's gold accent.", "choice", "Standard", choices=("Subtle", "Standard", "Rich"), keywords=("gold", "accent", "color")),
    SettingSpec("appearance/density", "appearance", "UI density", "Compact spacing for dense tables or comfortable padding.", "choice", "Comfortable", choices=("Comfortable", "Compact"), keywords=("density", "compact", "spacing")),
    SettingSpec("appearance/font_family", "appearance", "Font family", "Primary desktop interface font.", "choice", "Segoe UI", choices=("Segoe UI", "Inter", "Arial", "Georgia"), keywords=("font", "typography")),
    SettingSpec("appearance/font_size_pt", "appearance", "Base font size (pt)", "Global UI typography scale.", "float", 9.5, min_val=8.0, max_val=12.5, keywords=("font", "size", "scale")),
    SettingSpec("appearance/reduced_motion", "appearance", "Reduce motion", "Disable subtle fades, slides & splitter animations.", "bool", False, keywords=("animation", "motion", "reduced", "accessibility")),
    SettingSpec("appearance/animation_speed", "appearance", "Animation intensity", "Controls transition duration multiplier.", "choice", "Subtle (Fast)", choices=("Off", "Subtle (Fast)", "Smooth (Standard)"), keywords=("animation", "speed", "transition")),

    # Notifications
    SettingSpec("notifications/enabled", "notifications", "Enable in-app notifications", "Show subtle toast notifications for workspace events.", "bool", True, keywords=("toast", "alert", "notification")),
    SettingSpec("notifications/sync_complete", "notifications", "Sync completion alerts", "Notify when cloud synchronization completes.", "bool", True, keywords=("sync", "notification")),
    SettingSpec("notifications/sync_failed", "notifications", "Sync failure alerts", "Notify when cloud synchronization encounters an error.", "bool", True, keywords=("sync", "error", "notification")),
    SettingSpec("notifications/index_complete", "notifications", "Indexing completion alerts", "Notify when background indexing finishes.", "bool", True, keywords=("index", "notification")),
    SettingSpec("notifications/background_tasks", "notifications", "Background task alerts", "Notify on long-running task completion or failure.", "bool", True, keywords=("task", "worker", "notification")),

    # Performance & Resources
    SettingSpec("performance/max_workers", "performance", "Max concurrent background jobs", "Upper bound for concurrent indexing/sync workers.", "int", 2, min_val=1, max_val=8, keywords=("workers", "threads", "concurrency")),
    SettingSpec("performance/device_pref", "performance", "Compute device preference", "Device preference for local embeddings & reranking.", "choice", "Auto (GPU if available)", choices=("Auto (GPU if available)", "CPU Only"), keywords=("cpu", "gpu", "cuda", "device")),
    SettingSpec("performance/memory_conscious", "performance", "Memory-conscious mode", "Use smaller batches and unload idle caches aggressively.", "bool", False, keywords=("memory", "ram", "low")),
    SettingSpec("performance/auto_clean_cache", "performance", "Auto-clean stale discovery cache", "Remove cached scholarly API entries older than 30 days.", "bool", False, keywords=("cache", "cleanup")),
)

SPECS_BY_KEY = {s.key: s for s in SETTINGS_SPECS}
SPECS_BY_SECTION = {sec.id: [s for s in SETTINGS_SPECS if s.section == sec.id] for sec in SECTIONS}


def search_settings(query: str) -> List[SettingSpec]:
    """Search settings across all 14 sections by label, description, key, or keyword."""
    q = (query or "").strip().lower()
    if not q:
        return []
    hits: List[SettingSpec] = []
    for spec in SETTINGS_SPECS:
        haystack = " ".join([spec.key, spec.label, spec.description, spec.section, *spec.keywords]).lower()
        if q in haystack:
            hits.append(spec)
    return hits
