from __future__ import annotations

import re
from typing import Any


class CitationFormatter:
    """Deterministic, standard academic citation generator for APA, MLA, Chicago, and BibTeX."""

    @staticmethod
    def format_apa(data: dict[str, Any]) -> str:
        """APA 7th Edition format:
        Author, A. A., & Author, B. B. (Year). Title of article. Title of Periodical, volume(issue), pages. https://doi.org/xxxx
        """
        authors = data.get("authors") or []
        year = data.get("year")
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        parts = []

        # Authors
        if authors:
            apa_authors = CitationFormatter._format_apa_authors(authors)
            parts.append(f"{apa_authors}")
        else:
            parts.append("Unknown Author")

        # Year
        if year:
            parts.append(f"({year}).")
        else:
            parts.append("(n.d.).")

        # Title
        if title:
            parts.append(f"{title}.")

        # Journal / Venue + Vol / Issue / Pages
        pub_part = ""
        if journal:
            pub_part = f"{journal}"
            if volume:
                pub_part += f", {volume}"
                if issue:
                    pub_part += f"({issue})"
            if pages:
                pub_part += f", {pages}"
            pub_part += "."
            parts.append(pub_part)

        # DOI / URL
        if doi:
            clean_doi = CitationFormatter._clean_doi(doi)
            parts.append(f"https://doi.org/{clean_doi}")

        return " ".join(parts)

    @staticmethod
    def format_mla(data: dict[str, Any]) -> str:
        """MLA 9th Edition format:
        Author. "Title of Article." Title of Journal, vol. X, no. Y, Year, pp. Z-Z. DOI.
        """
        authors = data.get("authors") or []
        year = data.get("year")
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        parts = []

        # Authors
        if authors:
            mla_authors = CitationFormatter._format_mla_authors(authors)
            parts.append(f"{mla_authors}.")
        else:
            parts.append("Unknown Author.")

        # Title
        if title:
            parts.append(f'"{title}."')

        # Journal / Container
        journal_parts = []
        if journal:
            journal_parts.append(journal)
        if volume:
            journal_parts.append(f"vol. {volume}")
        if issue:
            journal_parts.append(f"no. {issue}")
        if year:
            journal_parts.append(str(year))
        if pages:
            if "-" in pages:
                journal_parts.append(f"pp. {pages}")
            else:
                journal_parts.append(f"p. {pages}")

        if journal_parts:
            parts.append(", ".join(journal_parts) + ".")

        if doi:
            clean_doi = CitationFormatter._clean_doi(doi)
            parts.append(f"https://doi.org/{clean_doi}")

        return " ".join(parts)

    @staticmethod
    def format_chicago(data: dict[str, Any]) -> str:
        """Chicago 17th Edition (Author-Date) format:
        Author, First. Year. "Title of Article." Journal Title Volume (Issue): Pages. https://doi.org/xxxx.
        """
        authors = data.get("authors") or []
        year = data.get("year")
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        parts = []

        if authors:
            chicago_authors = CitationFormatter._format_chicago_authors(authors)
            parts.append(f"{chicago_authors}.")
        else:
            parts.append("Unknown Author.")

        if year:
            parts.append(f"{year}.")
        else:
            parts.append("n.d.")

        if title:
            parts.append(f'"{title}."')

        if journal:
            loc = journal
            if volume:
                loc += f" {volume}"
                if issue:
                    loc += f" ({issue})"
            if pages:
                loc += f": {pages}"
            loc += "."
            parts.append(loc)

        if doi:
            clean_doi = CitationFormatter._clean_doi(doi)
            parts.append(f"https://doi.org/{clean_doi}")

        return " ".join(parts)

    @staticmethod
    def format_bibtex(data: dict[str, Any]) -> str:
        """BibTeX standard entry format."""
        authors = data.get("authors") or []
        year = data.get("year") or ""
        title = (data.get("title") or "").strip()
        journal = (data.get("journal") or data.get("venue") or "").strip()
        publisher = (data.get("publisher") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""
        abstract = (data.get("abstract") or "").strip()

        # Generate cite key: FirstAuthorSurnameYearFirstWord
        citekey = CitationFormatter._generate_citekey(authors, year, title)

        lines = [f"@article{{{citekey},"]
        if title:
            lines.append(f"  title = {{{title}}},")
        if authors:
            bib_authors = " and ".join(authors)
            lines.append(f"  author = {{{bib_authors}}},")
        if journal:
            lines.append(f"  journal = {{{journal}}},")
        if year:
            lines.append(f"  year = {{{year}}},")
        if volume:
            lines.append(f"  volume = {{{volume}}},")
        if issue:
            lines.append(f"  number = {{{issue}}},")
        if pages:
            lines.append(f"  pages = {{{pages}}},")
        if publisher:
            lines.append(f"  publisher = {{{publisher}}},")
        if doi:
            clean_doi = CitationFormatter._clean_doi(doi)
            lines.append(f"  doi = {{{clean_doi}}},")
            lines.append(f"  url = {{https://doi.org/{clean_doi}}},")
        if abstract:
            clean_abs = " ".join(abstract[:250].split())
            lines.append(f"  abstract = {{{clean_abs}...}},")

        # Strip trailing comma on last item
        if lines[-1].endswith(","):
            lines[-1] = lines[-1][:-1]
        lines.append("}")
        return "\n".join(lines)

    @staticmethod
    def validate_citation_completeness(data: dict[str, Any]) -> dict[str, Any]:
        """Check what metadata is present and what is missing for complete bibliographic citation."""
        missing = []
        if not data.get("authors"):
            missing.append("Authors")
        if not data.get("year"):
            missing.append("Publication Year")
        if not data.get("title"):
            missing.append("Title")
        if not (data.get("journal") or data.get("venue")):
            missing.append("Journal / Venue")
        if not (data.get("doi") or data.get("canonical_doi")):
            missing.append("DOI")

        is_complete = len(missing) == 0
        return {
            "is_complete": is_complete,
            "missing_fields": missing,
            "notice": "All key bibliographic fields present." if is_complete else f"Missing fields: {', '.join(missing)}",
        }

    # ── Helpers ──

    @staticmethod
    def _clean_doi(doi: str) -> str:
        clean = doi.strip().lower()
        for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
            if clean.startswith(prefix):
                clean = clean[len(prefix):]
        return clean.strip()

    @staticmethod
    def _generate_citekey(authors: list[str], year: Any, title: str) -> str:
        surname = "paper"
        if authors:
            first_author = authors[0].strip()
            tokens = first_author.split()
            if tokens:
                surname = re.sub(r"\W+", "", tokens[-1].lower())
        year_str = str(year) if year else "nodate"
        first_word = ""
        if title:
            words = [w.lower() for w in re.split(r"\W+", title) if w.lower() not in {"a", "an", "the", "on", "in", "for", "of", "and"}]
            if words:
                first_word = words[0][:10]
        return f"{surname}{year_str}{first_word}"

    @staticmethod
    def _format_apa_authors(authors: list[str]) -> str:
        formatted = []
        for name in authors:
            parts = name.strip().split()
            if len(parts) >= 2:
                surname = parts[-1]
                initials = " ".join(f"{p[0]}." for p in parts[:-1] if p)
                formatted.append(f"{surname}, {initials}")
            else:
                formatted.append(name.strip())

        if len(formatted) == 1:
            return formatted[0]
        if len(formatted) == 2:
            return f"{formatted[0]}, & {formatted[1]}"
        if len(formatted) <= 20:
            return ", ".join(formatted[:-1]) + f", & {formatted[-1]}"
        return ", ".join(formatted[:19]) + f", ... {formatted[-1]}"

    @staticmethod
    def _format_mla_authors(authors: list[str]) -> str:
        if not authors:
            return "Unknown"
        if len(authors) == 1:
            parts = authors[0].strip().split()
            if len(parts) >= 2:
                return f"{parts[-1]}, {' '.join(parts[:-1])}"
            return authors[0]
        if len(authors) == 2:
            parts1 = authors[0].strip().split()
            name1 = f"{parts1[-1]}, {' '.join(parts1[:-1])}" if len(parts1) >= 2 else authors[0]
            return f"{name1}, and {authors[1]}"
        parts1 = authors[0].strip().split()
        name1 = f"{parts1[-1]}, {' '.join(parts1[:-1])}" if len(parts1) >= 2 else authors[0]
        return f"{name1}, et al"

    @staticmethod
    def _format_chicago_authors(authors: list[str]) -> str:
        if not authors:
            return "Unknown"
        if len(authors) == 1:
            parts = authors[0].strip().split()
            if len(parts) >= 2:
                return f"{parts[-1]}, {' '.join(parts[:-1])}"
            return authors[0]
        if len(authors) <= 3:
            parts1 = authors[0].strip().split()
            name1 = f"{parts1[-1]}, {' '.join(parts1[:-1])}" if len(parts1) >= 2 else authors[0]
            rest = ", ".join(authors[1:-1])
            if rest:
                return f"{name1}, {rest}, and {authors[-1]}"
            return f"{name1} and {authors[1]}"
        parts1 = authors[0].strip().split()
        name1 = f"{parts1[-1]}, {' '.join(parts1[:-1])}" if len(parts1) >= 2 else authors[0]
        return f"{name1} et al"

    @staticmethod
    def format_ieee(data: dict[str, Any], index: int = 1) -> str:
        """IEEE standard format:
        [1] A. Author and B. Author, "Title of article," Journal, vol. X, no. Y, pp. Z-Z, Month, Year, doi: xxxx.
        """
        authors = data.get("authors") or []
        year = data.get("year")
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or data.get("booktitle") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        author_str = "Unknown Author"
        if authors:
            formatted_authors = []
            for name in authors:
                pts = name.strip().split()
                if len(pts) >= 2:
                    initials = " ".join(f"{p[0]}." for p in pts[:-1])
                    formatted_authors.append(f"{initials} {pts[-1]}")
                else:
                    formatted_authors.append(name.strip())
            if len(formatted_authors) == 1:
                author_str = formatted_authors[0]
            elif len(formatted_authors) == 2:
                author_str = f"{formatted_authors[0]} and {formatted_authors[1]}"
            elif len(formatted_authors) <= 6:
                author_str = ", ".join(formatted_authors[:-1]) + f", and {formatted_authors[-1]}"
            else:
                author_str = f"{formatted_authors[0]} et al."

        pub_parts = []
        if journal:
            pub_parts.append(f'"{title}," in {journal}' if "inproceedings" in str(data.get("entry_type", "")) else f'"{title}," {journal}')
        elif title:
            pub_parts.append(f'"{title}"')

        if volume:
            pub_parts.append(f"vol. {volume}")
        if issue:
            pub_parts.append(f"no. {issue}")
        if pages:
            pub_parts.append(f"pp. {pages}")
        if year:
            pub_parts.append(str(year))

        pub_str = ", ".join(pub_parts) + "."
        doi_str = f" doi: {CitationFormatter._clean_doi(doi)}." if doi else ""
        return f"[{index}] {author_str}, {pub_str}{doi_str}"

    @staticmethod
    def format_harvard(data: dict[str, Any]) -> str:
        """Harvard style format:
        Author, A.A., Year. Title of article. Journal Title, Volume(Issue), pp.pages.
        """
        authors = data.get("authors") or []
        year = data.get("year") or "n.d."
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        author_str = CitationFormatter._format_apa_authors(authors) if authors else "Unknown"
        loc = ""
        if journal:
            loc = f"{journal}"
            if volume:
                loc += f", {volume}"
                if issue:
                    loc += f"({issue})"
            if pages:
                loc += f", pp.{pages}"
            loc += "."

        doi_str = f" Available at: https://doi.org/{CitationFormatter._clean_doi(doi)}" if doi else ""
        return f"{author_str}, {year}. {title}. {loc}{doi_str}".strip()

    @staticmethod
    def format_vancouver(data: dict[str, Any], index: int = 1) -> str:
        """Vancouver style:
        1. Author AA, Author BB. Title of article. Journal Title. Year;Volume(Issue):pages.
        """
        authors = data.get("authors") or []
        year = data.get("year") or ""
        title = (data.get("title") or "").strip().rstrip(".")
        journal = (data.get("journal") or data.get("venue") or "").strip()
        volume = (data.get("volume") or "").strip()
        issue = (data.get("issue") or "").strip()
        pages = (data.get("pages") or "").strip()
        doi = data.get("canonical_doi") or data.get("doi") or ""

        author_parts = []
        for name in authors[:6]:
            pts = name.strip().split()
            if len(pts) >= 2:
                inits = "".join(p[0].upper() for p in pts[:-1])
                author_parts.append(f"{pts[-1]} {inits}")
            else:
                author_parts.append(name.strip())
        if len(authors) > 6:
            author_parts.append("et al.")
        author_str = ", ".join(author_parts) if author_parts else "Unknown"

        loc = f"{journal}. " if journal else ""
        if year:
            loc += f"{year}"
        if volume:
            loc += f";{volume}"
            if issue:
                loc += f"({issue})"
        if pages:
            loc += f":{pages}"
        loc += "."

        doi_str = f" doi: {CitationFormatter._clean_doi(doi)}" if doi else ""
        return f"{index}. {author_str}. {title}. {loc}{doi_str}".strip()

