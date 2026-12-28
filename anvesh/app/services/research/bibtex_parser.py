"""
Phase 6 — Robust Bibliography & BibTeX Parser Service.

Handles:
- Full BibTeX parsing preserving verbatim citation keys.
- Nested braces, escaped LaTeX symbols, accents, multiline attributes.
- Malformed syntax recovery with structured diagnostics.
- Duplicate citation key resolution.
- RIS file parsing.
- DOI list and raw reference text parsing.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ParsedReferenceEntry:
    citation_key: str
    entry_type: str
    title: str = ""
    authors: str = ""
    year: Optional[int] = None
    journal: str = ""
    booktitle: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    doi: str = ""
    url: str = ""
    raw_text: str = ""
    extra_fields: Dict[str, str] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


@dataclass
class ParseDiagnostics:
    total_found: int = 0
    successfully_parsed: int = 0
    failed_entries: int = 0
    duplicate_keys: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


class BibTeXParserService:
    """Production-grade bibliographic parser for BibTeX, RIS, DOI lists, and raw reference text."""

    # Common LaTeX accent replacements
    LATEX_ACCENTS = [
        (r"\\'([a-zA-Z])", r"\1"),
        (r'\\"([a-zA-Z])', r"\1"),
        (r"\\`([a-zA-Z])", r"\1"),
        (r"\\\^([a-zA-Z])", r"\1"),
        (r"\\~([a-zA-Z])", r"\1"),
        (r"\\c\{([a-zA-Z])\}", r"\1"),
        (r"\\v\{([a-zA-Z])\}", r"\1"),
        (r"\\u\{([a-zA-Z])\}", r"\1"),
        (r"\\k\{([a-zA-Z])\}", r"\1"),
        (r"\\=([a-zA-Z])", r"\1"),
        (r"\\\.([a-zA-Z])", r"\1"),
        (r"\\([&%$#_{}])", r"\1"),  # Escaped characters like \&, \%, etc.
    ]

    DOI_PATTERN = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")

    def clean_latex(self, text: str) -> str:
        """Strips LaTeX formatting, accents, and outer braces while preserving textual content."""
        if not text:
            return ""
        res = text.strip()
        for pat, repl in self.LATEX_ACCENTS:
            res = re.sub(pat, repl, res)
        # Strip outer braces { ... } if matched
        while res.startswith("{") and res.endswith("}"):
            res = res[1:-1].strip()
        while res.startswith('"') and res.endswith('"'):
            res = res[1:-1].strip()
        # Clean any remaining inline braces
        res = re.sub(r"[{}]", "", res)
        # Normalize whitespace
        res = re.sub(r"\s+", " ", res)
        return unicodedata.normalize("NFKC", res).strip()

    def parse_bibtex(self, text: str) -> Tuple[List[ParsedReferenceEntry], ParseDiagnostics]:
        """
        Parses BibTeX text non-destructively, preserving citation keys and handling
        multiline and malformed entries.
        """
        diagnostics = ParseDiagnostics()
        entries: List[ParsedReferenceEntry] = []
        seen_keys: Dict[str, int] = {}

        # Tokenize by top-level @entry_type{...}
        # We use a state machine scanner to respect nested braces inside fields.
        i = 0
        n = len(text)
        while i < n:
            at_idx = text.find("@", i)
            if at_idx == -1:
                break

            # Find opening brace or parenthesis
            open_bracket_idx = -1
            open_char = ""
            close_char = ""
            for k in range(at_idx + 1, min(at_idx + 50, n)):
                if text[k] in ("{", "("):
                    open_bracket_idx = k
                    open_char = text[k]
                    close_char = "}" if open_char == "{" else ")"
                    break

            if open_bracket_idx == -1:
                i = at_idx + 1
                continue

            entry_type = text[at_idx + 1 : open_bracket_idx].strip().lower()

            # Ignore non-bibliographic entries like @comment, @preamble, @string
            if entry_type in ("comment", "preamble", "string"):
                # Find matching closing bracket
                depth = 1
                curr = open_bracket_idx + 1
                while curr < n and depth > 0:
                    if text[curr] == open_char:
                        depth += 1
                    elif text[curr] == close_char:
                        depth -= 1
                    curr += 1
                i = curr
                continue

            # Now find the matching end brace for the entry
            depth = 1
            curr = open_bracket_idx + 1
            in_quote = False
            while curr < n and depth > 0:
                ch = text[curr]
                if ch == '"' and text[curr - 1] != "\\":
                    in_quote = not in_quote
                elif not in_quote:
                    if ch == open_char:
                        depth += 1
                    elif ch == close_char:
                        depth -= 1
                curr += 1

            raw_entry = text[at_idx:curr]
            diagnostics.total_found += 1

            try:
                body = text[open_bracket_idx + 1 : curr - 1]
                entry = self._parse_bibtex_body(entry_type, body, raw_entry)
                
                # Check for duplicate citation key
                raw_key = entry.citation_key
                if raw_key in seen_keys:
                    seen_keys[raw_key] += 1
                    disambiguated = f"{raw_key}_dup{seen_keys[raw_key]}"
                    diagnostics.duplicate_keys.append(raw_key)
                    entry.warnings.append(f"Duplicate key '{raw_key}' disambiguated to '{disambiguated}'")
                    entry.citation_key = disambiguated
                else:
                    seen_keys[raw_key] = 1

                entries.append(entry)
                diagnostics.successfully_parsed += 1
            except Exception as e:
                diagnostics.failed_entries += 1
                diagnostics.errors.append(f"Failed to parse entry starting at char {at_idx}: {str(e)}")

            i = curr

        return entries, diagnostics

    def _parse_bibtex_body(self, entry_type: str, body: str, raw_entry: str) -> ParsedReferenceEntry:
        """Parses the citation key and key-value fields inside the entry body."""
        body = body.strip()
        first_comma = body.find(",")
        if first_comma == -1:
            citation_key = body.strip()
            fields_str = ""
        else:
            citation_key = body[:first_comma].strip()
            fields_str = body[first_comma + 1 :].strip()

        # Parse key-value pairs
        raw_fields = self._parse_fields(fields_str)

        clean_fields: Dict[str, str] = {}
        for k, v in raw_fields.items():
            clean_fields[k.lower()] = self.clean_latex(v)

        # Extract normalized attributes
        title = clean_fields.get("title", "")
        authors = clean_fields.get("author", clean_fields.get("authors", ""))
        journal = clean_fields.get("journal", clean_fields.get("journaltitle", ""))
        booktitle = clean_fields.get("booktitle", "")
        volume = clean_fields.get("volume", "")
        issue = clean_fields.get("number", clean_fields.get("issue", ""))
        pages = clean_fields.get("pages", "")
        publisher = clean_fields.get("publisher", "")
        url = clean_fields.get("url", "")

        # Extract & validate DOI
        doi = clean_fields.get("doi", "")
        if not doi and url:
            doi_match = self.DOI_PATTERN.search(url)
            if doi_match:
                doi = doi_match.group(0)
        elif doi:
            doi_match = self.DOI_PATTERN.search(doi)
            if doi_match:
                doi = doi_match.group(0)

        # Parse year
        year_val: Optional[int] = None
        raw_year = clean_fields.get("year", clean_fields.get("date", ""))
        if raw_year:
            match = re.search(r"\b(19\d\d|20\d\d)\b", raw_year)
            if match:
                year_val = int(match.group(1))

        # Remaining extra fields
        standard_keys = {
            "title", "author", "authors", "journal", "journaltitle", "booktitle",
            "volume", "number", "issue", "pages", "publisher", "url", "doi", "year", "date"
        }
        extra = {k: v for k, v in clean_fields.items() if k not in standard_keys}

        entry = ParsedReferenceEntry(
            citation_key=citation_key,
            entry_type=entry_type,
            title=title,
            authors=authors,
            year=year_val,
            journal=journal,
            booktitle=booktitle,
            volume=volume,
            issue=issue,
            pages=pages,
            publisher=publisher,
            doi=doi,
            url=url,
            raw_text=raw_entry,
            extra_fields=extra,
        )

        if not title:
            entry.warnings.append("Missing title")
        if not authors:
            entry.warnings.append("Missing authors")
        if not year_val:
            entry.warnings.append("Missing publication year")

        return entry

    def _parse_fields(self, fields_str: str) -> Dict[str, str]:
        """Tokenizes key = {value} or key = "value" pairs, handling nested braces and multiline strings."""
        result: Dict[str, str] = {}
        i = 0
        n = len(fields_str)

        while i < n:
            # Skip commas and whitespaces
            while i < n and fields_str[i] in (" ", "\t", "\n", "\r", ","):
                i += 1
            if i >= n:
                break

            # Find '='
            eq_idx = fields_str.find("=", i)
            if eq_idx == -1:
                break

            key = fields_str[i:eq_idx].strip()
            val_start = eq_idx + 1

            # Skip whitespace after '='
            while val_start < n and fields_str[val_start] in (" ", "\t", "\n", "\r"):
                val_start += 1
            if val_start >= n:
                break

            first_char = fields_str[val_start]
            if first_char == "{":
                # Find matching brace
                depth = 1
                curr = val_start + 1
                while curr < n and depth > 0:
                    if fields_str[curr] == "{":
                        depth += 1
                    elif fields_str[curr] == "}":
                        depth -= 1
                    curr += 1
                val = fields_str[val_start + 1 : curr - 1]
                i = curr
            elif first_char == '"':
                # Find matching quote
                curr = val_start + 1
                while curr < n:
                    if fields_str[curr] == '"' and fields_str[curr - 1] != "\\":
                        break
                    curr += 1
                val = fields_str[val_start + 1 : curr]
                i = curr + 1
            else:
                # Bare value until comma or end
                curr = val_start
                while curr < n and fields_str[curr] not in (",", "\n", "}"):
                    curr += 1
                val = fields_str[val_start:curr].strip()
                i = curr

            result[key] = val

        return result

    def parse_ris(self, text: str) -> Tuple[List[ParsedReferenceEntry], ParseDiagnostics]:
        """Parses RIS formatted bibliography."""
        diagnostics = ParseDiagnostics()
        entries: List[ParsedReferenceEntry] = []
        records = re.split(r"\nER\s+-\s*", text)

        for rec in records:
            rec = rec.strip()
            if not rec:
                continue
            diagnostics.total_found += 1
            lines = rec.splitlines()
            current_tag = ""
            fields: Dict[str, List[str]] = {}

            for line in lines:
                m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line)
                if m:
                    current_tag = m.group(1)
                    val = m.group(2).strip()
                    fields.setdefault(current_tag, []).append(val)
                elif current_tag:
                    fields[current_tag][-1] += " " + line.strip()

            entry_type = fields.get("TY", ["JOUR"])[0].lower()
            authors = " and ".join(fields.get("AU", fields.get("A1", [])))
            title = fields.get("TI", fields.get("T1", [""]))[0]
            year_val: Optional[int] = None
            py = fields.get("PY", fields.get("Y1", [""]))[0]
            if py:
                ym = re.search(r"\b(19\d\d|20\d\d)\b", py)
                if ym:
                    year_val = int(ym.group(1))

            doi = fields.get("DO", [""])[0]
            if not doi:
                for v in fields.get("UR", []):
                    dm = self.DOI_PATTERN.search(v)
                    if dm:
                        doi = dm.group(0)
                        break

            # Synthesize stable citation key
            first_author = authors.split(",")[0].split()[0].lower() if authors else "ref"
            first_author = re.sub(r"[^a-z0-9]", "", first_author) or "ref"
            key = f"{first_author}{year_val or 'unknown'}_{len(entries)+1}"

            entry = ParsedReferenceEntry(
                citation_key=key,
                entry_type=entry_type,
                title=title,
                authors=authors,
                year=year_val,
                journal=fields.get("JO", fields.get("JF", [""]))[0],
                volume=fields.get("VL", [""])[0],
                issue=fields.get("IS", [""])[0],
                pages=f"{fields.get('SP', [''])[0]}-{fields.get('EP', [''])[0]}".strip("-"),
                publisher=fields.get("PB", [""])[0],
                doi=doi,
                url=fields.get("UR", [""])[0],
                raw_text=rec,
            )
            entries.append(entry)
            diagnostics.successfully_parsed += 1

        return entries, diagnostics

    def parse_doi_list(self, text: str) -> Tuple[List[ParsedReferenceEntry], ParseDiagnostics]:
        """Extracts DOIs from a plain text list or unstructured text."""
        diagnostics = ParseDiagnostics()
        entries: List[ParsedReferenceEntry] = []
        dois = set(self.DOI_PATTERN.findall(text))
        diagnostics.total_found = len(dois)

        for idx, doi in enumerate(sorted(dois)):
            key = f"doi_ref_{idx+1}"
            entry = ParsedReferenceEntry(
                citation_key=key,
                entry_type="article",
                title="",
                authors="",
                doi=doi,
                url=f"https://doi.org/{doi}",
                raw_text=doi,
            )
            entries.append(entry)
            diagnostics.successfully_parsed += 1

        return entries, diagnostics

    def parse_text_references(self, text: str) -> Tuple[List[ParsedReferenceEntry], ParseDiagnostics]:
        """Parses numbered or author-year formatted plaintext reference lists."""
        diagnostics = ParseDiagnostics()
        entries: List[ParsedReferenceEntry] = []

        # Split on numbered list items [1] or 1. or author-year paragraphs
        pattern = re.compile(r"(?:^|\n)\s*(?:\[(\d+)\]|(\d+)\.)\s*")
        parts = pattern.split(text)

        if len(parts) > 2:
            # Numbered list format
            items = []
            for i in range(1, len(parts), 3):
                num = parts[i] or parts[i + 1]
                content = parts[i + 2].strip() if i + 2 < len(parts) else ""
                if content:
                    items.append((num, content))

            diagnostics.total_found = len(items)
            for num, content in items:
                year_match = re.search(r"\b(19\d\d|20\d\d)\b", content)
                year_val = int(year_match.group(1)) if year_match else None
                doi_match = self.DOI_PATTERN.search(content)
                doi = doi_match.group(0) if doi_match else ""

                entry = ParsedReferenceEntry(
                    citation_key=f"ref_{num}",
                    entry_type="article",
                    title=content[:150],  # Preliminary slice
                    authors="",
                    year=year_val,
                    doi=doi,
                    raw_text=content,
                )
                entries.append(entry)
                diagnostics.successfully_parsed += 1
        else:
            # Paragraph-by-paragraph split
            paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
            diagnostics.total_found = len(paragraphs)
            for idx, p in enumerate(paragraphs):
                if len(p) < 20:
                    continue
                year_match = re.search(r"\b(19\d\d|20\d\d)\b", p)
                year_val = int(year_match.group(1)) if year_match else None
                doi_match = self.DOI_PATTERN.search(p)
                doi = doi_match.group(0) if doi_match else ""

                entry = ParsedReferenceEntry(
                    citation_key=f"ref_{idx+1}",
                    entry_type="article",
                    title=p[:150],
                    authors="",
                    year=year_val,
                    doi=doi,
                    raw_text=p,
                )
                entries.append(entry)
                diagnostics.successfully_parsed += 1

        return entries, diagnostics
