"""Quote-verifier provenance check (200x plan §3.1-D, tranche 1: WS-B).

Provenance invariant: every ``verbatim_quote`` must be a substring of the
local excerpt file it cites, and that excerpt's SHA-256 must equal the
row's ``file_hash_sha256``. This one check is what makes an unsupervised
Archivist safe; without it, autonomy means fabrication at scale.

Scope of this tranche is deliberately narrow (stdlib only, no network, no
Trove client). ``verify_case_quotes`` is a library function; wiring it into
``methodology/verify.py`` is a later, separate step.

Normalisation is intentionally conservative — v1 makes NO fuzzy matching
and NO punctuation stripping. A quote that differs in punctuation, hyphenation
or wording will (correctly, for provenance) fail even if it is semantically
the same passage. Only the transformations documented on
:func:`normalize_text` are applied.
"""

from __future__ import annotations

import csv
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from src.source_table import sha256_file

_WHITESPACE_RE = re.compile(r"\s+")


# Typographic characters that stand for the same text as their ASCII form.
# Folding these cannot change a word or a number: they are glyph choices made
# by typesetters and OCR, not different characters.
_TYPOGRAPHIC_FOLDS = str.maketrans(
    {
        "\u2018": "'",  # left single quotation mark
        "\u2019": "'",  # right single quotation mark (apostrophe)
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",  # prime
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2033": '"',
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2012": "-",
        "\u2010": "-",  # hyphen
        "\u2011": "-",  # non-breaking hyphen
        "\u2015": "-",
        "\u2212": "-",  # minus sign
        "\u2026": "...",  # horizontal ellipsis
        "\u017f": "s",  # long s, a typesetting glyph of s
    }
)
# Characters that carry no text at all. Removed rather than folded.
_INVISIBLE = str.maketrans(
    {
        "\u00ad": None,  # soft hyphen
        "\u200b": None,  # zero-width space
        "\u200c": None,
        "\u200d": None,
        "\u2060": None,
        "\ufeff": None,
    }
)
# A hyphen at the end of a line joins two halves of one word in OCR text and
# in typeset columns. The line break is what makes the hyphen soft.
_LINE_BREAK_HYPHEN_RE = re.compile(
    r"[-\u2010\u2011\u2012\u2013\u2014\u2015\u2212]\s*\n\s*"
)

# A quote that ends on one of these words is very likely truncated: they are
# function words that cannot end a complete statement of evidence.
_DANGLING_WORDS = frozenset(
    "a an and as at be been before after but by for from had has have in into "
    "is it its of on or that the their then to was were when which while with".split()
)


def _loose_form(text: str) -> str:
    """Drop hyphens and line-break hyphenation, then normalize.

    Used only for the second tier of :func:`quote_matches`, and only when
    the source actually contains a hyphenated line break. Both sides lose
    every hyphen, so a word joined at a line break and the same word written
    with a hyphen compare equal.
    """
    return normalize_text(_LINE_BREAK_HYPHEN_RE.sub("", text)).replace("-", "")


_TERMINAL_PUNCTUATION = ".!?…:\""


def _ends_on_a_dangling_word(quote: str) -> bool:
    """True for a fragment that stops on a function word with no terminator.

    A complete quote ends with punctuation; a fragment cut mid-sentence ends
    on a word like "after" or "the". Requiring the missing terminator keeps
    a legitimate quote that happens to end on such a word ("... he would
    meet.") out of this rule.
    """
    text = normalize_text(quote).rstrip()
    if not text or text[-1] in _TERMINAL_PUNCTUATION:
        return False
    words = text.split()
    return bool(words) and words[-1].strip("'\"").lower() in _DANGLING_WORDS


def normalize_text(text: str) -> str:
    """Normalize text for quote comparison. Exactly these steps, in order:

    1. Remove characters that carry no text: soft hyphens and zero-width
       characters.
    2. Unicode NFKC normalisation (compatibility decomposition followed by
       canonical composition), so e.g. full-width characters and ligatures
       fold to their standard forms and a no-break space folds to a space.
    3. Fold typographic glyph variants to ASCII: curly quotes to ``'``/``"``,
       en/em dashes and the minus sign to ``-``, the ellipsis character to
       ``...``, and the long s to ``s``. A glyph choice cannot turn one word
       or number into another.
    4. Line endings unified to ``\n``: ``\r\n`` and lone ``\r`` become ``\n``.
    5. Every run of whitespace (spaces, tabs, newlines) collapses to a single
       ASCII space.
    6. Leading and trailing whitespace is stripped.

    Still no case folding, no accent folding and no fuzzy matching: a changed
    letter or digit must keep a quote from matching. ``None`` and empty
    strings normalize to ``""``.
    """
    if not text:
        return ""
    without_invisibles = text.translate(_INVISIBLE)
    normalized = unicodedata.normalize("NFKC", without_invisibles)
    normalized = normalized.translate(_TYPOGRAPHIC_FOLDS)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def quote_matches(quote: str, text: str) -> bool:
    """True iff the quote is evidence of the text, within a written policy.

    Three rules, in order:

    1. **Typography is tolerated.** The quote matches when its normalized
       form is a substring of the normalized text, where normalization folds
       glyph variants only (see :func:`normalize_text`).
    2. **Line-break hyphenation is tolerated.** When the text splits a word
       with a hyphen at a line break, the quote may write the word joined or
       hyphenated. This tier runs only when the text has such a break, so a
       hyphen the source never had is not invented.
    3. **A truncated quote is refused.** A quote that stops on a function
       word while the source continues is not evidence: it drops the rest of
       the statement.

    Lexical edits are never tolerated. A changed letter, digit, negation or
    name keeps the quote from matching, because accepting one would let a
    fabricated quote pass as provenance. An empty quote never matches.
    """
    needle = normalize_text(quote)
    if not needle:
        return False
    haystack = normalize_text(text)
    matched = needle in haystack
    if not matched and _LINE_BREAK_HYPHEN_RE.search(text):
        loose_needle = needle.replace("-", "")
        matched = bool(loose_needle) and loose_needle in _loose_form(text)
    if not matched:
        return False
    if _ends_on_a_dangling_word(quote):
        tail_start = haystack.find(needle) + len(needle)
        if haystack[tail_start:].strip():
            return False
    return True


@dataclass
class QuoteCheck:
    """Result of verifying one quote against one excerpt file."""

    source_id: str = ""
    ok: bool = False
    errors: list[str] = field(default_factory=list)
    excerpt_path: str | None = None


@dataclass
class CaseQuoteReport:
    """Aggregate result of :func:`verify_case_quotes` for one case.

    ``checks`` holds one :class:`QuoteCheck` per data row (in file order);
    ``failures`` is the subset that failed. ``rows_checked`` counts data
    rows only, never the header.
    """

    rows_checked: int = 0
    failures: list[QuoteCheck] = field(default_factory=list)
    checks: list[QuoteCheck] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def verify_quote(
    quote: str,
    excerpt_path: str | Path | None,
    expected_sha256: str | None = None,
    source_id: str = "",
) -> QuoteCheck:
    """Verify one quote against one excerpt file.

    Errors (all applicable errors are reported, not just the first):

    - empty/whitespace-only quote → ``"empty quote"``;
    - excerpt missing or unreadable → ``"excerpt not found: …"`` (hash and
      quote checks are then skipped, because there is nothing to check);
    - ``expected_sha256`` given (non-empty) and not equal to
      ``sha256_file(excerpt)`` → ``"hash mismatch: …"``;
    - excerpt is not valid UTF-8 → ``"excerpt is not valid utf-8: …"``.
      Decoding is **strict** UTF-8 by design: evidence excerpts are text
      files, and silently replacing undecodable bytes could hide a corrupt
      or wrong excerpt behind a passing substring match;
    - quote does not match the excerpt text → ``"quote not found in excerpt"``.
    """
    errors: list[str] = []
    path = (
        Path(excerpt_path)
        if excerpt_path is not None and str(excerpt_path) != ""
        else None
    )
    path_label = str(path) if path is not None else None

    if not normalize_text(quote):
        errors.append("empty quote")

    if path is None or not path.is_file():
        errors.append(f"excerpt not found: {excerpt_path}")
        return QuoteCheck(
            source_id=source_id,
            ok=False,
            errors=errors,
            excerpt_path=path_label,
        )

    if expected_sha256 and str(expected_sha256).strip():
        expected = str(expected_sha256).strip().lower()
        try:
            actual = sha256_file(path)
        except OSError as exc:
            errors.append(f"could not hash excerpt: {exc}")
        else:
            if actual != expected:
                errors.append(
                    f"hash mismatch: expected {expected}, got {actual}"
                )

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"excerpt is not valid utf-8: {exc}")
    except OSError as exc:
        errors.append(f"could not read excerpt: {exc}")
    else:
        if not quote_matches(quote, text):
            errors.append("quote not found in excerpt")

    return QuoteCheck(
        source_id=source_id,
        ok=not errors,
        errors=errors,
        excerpt_path=path_label,
    )


@dataclass
class _CachedExcerpt:
    """One excerpt file read once for a whole ``verify_case_quotes`` call.

    Exactly one of ``normalized_text`` / ``decode_error`` / ``read_error``
    describes the content outcome; ``sha256`` is computed lazily from the
    same bytes on first need (rows with a blank expected hash never pay
    for it, matching :func:`verify_quote`).
    """

    path: Path
    normalized_text: str | None = None
    decode_error: str | None = None
    read_error: str | None = None
    data: bytes | None = None
    sha256: str | None = None


def _load_excerpt(path: Path) -> _CachedExcerpt:
    cached = _CachedExcerpt(path=path)
    try:
        cached.data = path.read_bytes()
    except OSError as exc:
        cached.read_error = str(exc)
        return cached
    try:
        cached.normalized_text = normalize_text(cached.data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        cached.decode_error = str(exc)
    return cached


def _check_cached_quote(
    quote: str,
    cached: _CachedExcerpt,
    expected_sha256: str | None = None,
    source_id: str = "",
) -> QuoteCheck:
    """``verify_quote`` for an already-loaded excerpt; same errors/order."""
    errors: list[str] = []
    needle = normalize_text(quote)
    if not needle:
        errors.append("empty quote")

    if expected_sha256 and str(expected_sha256).strip():
        expected = str(expected_sha256).strip().lower()
        if cached.read_error is not None:
            errors.append(f"could not hash excerpt: {cached.read_error}")
        else:
            if cached.sha256 is None:
                cached.sha256 = hashlib.sha256(cached.data or b"").hexdigest()
                cached.data = None  # bytes no longer needed once hashed
            if cached.sha256 != expected:
                errors.append(f"hash mismatch: expected {expected}, got {cached.sha256}")

    if cached.read_error is not None:
        errors.append(f"could not read excerpt: {cached.read_error}")
    elif cached.decode_error is not None:
        errors.append(f"excerpt is not valid utf-8: {cached.decode_error}")
    elif not quote_matches(quote, cached.normalized_text or ""):
        errors.append("quote not found in excerpt")

    return QuoteCheck(
        source_id=source_id,
        ok=not errors,
        errors=errors,
        excerpt_path=str(cached.path),
    )


def verify_case_quotes(case_dir: str | Path) -> CaseQuoteReport:
    """Verify every quote in ``<case_dir>/sources.csv`` against its excerpt.

    For each data row, the excerpt path is ``case_dir / url_or_reference``,
    resolved and required to stay under ``case_dir/evidence/`` (a ``..``
    or absolute reference escaping the case, and any in-case file outside
    ``evidence/`` — e.g. a gitignored ``raw/`` lead — is unverifiable:
    only an ``evidence/`` excerpt can back a row). A row whose
    ``url_or_reference`` is empty, a remote URL, escapes the case, or is
    otherwise not an existing local file is a failure with
    ``"unverifiable: no local excerpt"`` — it is never silently passed,
    because provenance cannot be machine-checked without the excerpt.
    Existing files are checked against one cached read per excerpt (the
    same checks as :func:`verify_quote`). The row's
    ``file_hash_sha256`` is REQUIRED here (unlike the direct
    :func:`verify_quote` API): a blank hash is a failure
    (``"missing file_hash_sha256"``), because the invariant is both the
    substring check and hash equality. A ``sources.csv`` that is not
    valid UTF-8 is reported as a failure, never raised.

    Header expectations are deliberately loose (columns are read by name
    with defaults); full schema validation stays in
    :mod:`src.source_table`. Wholly blank rows are skipped and not counted.

    Edge cases:

    - Header-only ``sources.csv`` → ``rows_checked=0`` and ``ok=True``.
      This vacuous pass is documented behaviour: there are no quotes to
      fabricate, and other checks (e.g. maturity criteria) own the
      "does this case have enough sources" question.
    - Missing ``sources.csv`` → ``rows_checked=0``, ``ok=False``, with one
      failure check naming the missing file (mirrors the report style of
      ``src.source_table.validate_case``, which reports rather than raises).
    """
    base = Path(case_dir)
    sources_path = base / "sources.csv"
    report = CaseQuoteReport()

    if not sources_path.is_file():
        check = QuoteCheck(
            source_id="",
            ok=False,
            errors=[f"missing sources.csv: {sources_path}"],
            excerpt_path=None,
        )
        report.checks.append(check)
        report.failures.append(check)
        return report

    try:
        with sources_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except UnicodeDecodeError as exc:
        check = QuoteCheck(
            source_id="",
            ok=False,
            errors=[f"sources.csv is not valid utf-8: {exc}"],
            excerpt_path=None,
        )
        report.checks.append(check)
        report.failures.append(check)
        return report
    except (csv.Error, OSError) as exc:
        check = QuoteCheck(
            source_id="",
            ok=False,
            errors=[f"sources.csv unreadable: {exc}"],
            excerpt_path=None,
        )
        report.checks.append(check)
        report.failures.append(check)
        return report

    base_resolved = base.resolve()
    # Lexical prefix only (not .resolve()d): an evidence/ symlink that
    # points outside the case must not widen what can back a row.
    evidence_dir = base_resolved / "evidence"
    # Per-call excerpt cache: rows citing the same excerpt share one read,
    # hash and normalisation instead of repeating all three per row. The
    # cache lives only for this call (one snapshot of each file), so a
    # later call always re-reads from disk.
    excerpt_cache: dict[Path, _CachedExcerpt] = {}

    for row in rows:
        values = [
            value.strip()
            for value in row.values()
            if isinstance(value, str)
        ]
        if not any(values):
            continue

        source_id = (row.get("source_id") or "").strip()
        quote = row.get("verbatim_quote") or ""
        reference = (row.get("url_or_reference") or "").strip()
        expected_text = (row.get("file_hash_sha256") or "").strip()
        expected = expected_text or None

        report.rows_checked += 1
        pre_errors = [] if expected_text else ["missing file_hash_sha256"]
        local = (base / reference).resolve() if reference else None
        if (
            local is None
            or not local.is_relative_to(evidence_dir)
            or not local.is_file()
        ):
            check = QuoteCheck(
                source_id=source_id,
                ok=False,
                errors=pre_errors + ["unverifiable: no local excerpt"],
                excerpt_path=reference or None,
            )
        else:
            cached = excerpt_cache.get(local)
            if cached is None:
                cached = _load_excerpt(local)
                excerpt_cache[local] = cached
            check = _check_cached_quote(
                quote,
                cached,
                expected_sha256=expected,
                source_id=source_id,
            )
            if pre_errors:
                check.errors = pre_errors + check.errors
                check.ok = False
        report.checks.append(check)
        if not check.ok:
            report.failures.append(check)

    return report
