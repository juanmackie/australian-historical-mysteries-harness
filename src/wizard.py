"""Case intake and next-step wizard.

Two jobs:

* **Start a case** from a short reference such as ``VHR S766``, a wreck
  database id, or a plain name. The wizard creates a numbered case from the
  template, records the register URL and the open questions, and never invents
  a source or a coordinate.
* **Work through a case** with ``--next``: read the case files and print the
  next concrete steps.

Usage::

    python -m src.wizard "VHR S766"
    python -m src.wizard "VHR S766" --yes          # no questions
    python -m src.wizard --next 002-vhr-s766
    python -m src.wizard --next 002-vhr-s766 --json

Exit codes: 0 created or listed, 2 consultation required, 1 error.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from src.connectors.shipwreck_register_import import CANDIDATE_FIELDS
from src.source_table import SOURCE_FIELDS
from src.types import RANKED_OUTPUT_BY_TYPE, RANKED_OUTPUT_LEGACY

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"

VHR_BASE = "https://vhd.heritagecouncil.vic.gov.au/shipwrecks"
AUCHD_PAGE = "https://www.dcceew.gov.au/parks-heritage/heritage/underwater-heritage/auchd"

KINDS = {
    "1": "wreck-matching",
    "2": "drift-feasibility",
    "3": "other",
}

_VHR_RE = re.compile(r"^(?:vhr|vhd|hv)\s*[-:#]?\s*s?(\d{1,4})$", re.IGNORECASE)
_AUCHD_RE = re.compile(r"^(?:auchd|ansdb)\s*[-:#]?\s*(\d{1,7})$", re.IGNORECASE)


@dataclass(frozen=True)
class CaseReference:
    raw: str
    kind: str
    identifier: str
    title: str
    record_url: str | None
    access_note: str


@dataclass(frozen=True)
class IntakeAnswers:
    title: str
    kind: str = "wreck-matching"
    event_date: str = ""
    reference_point: str = ""
    heritage_gate: str = "unassessed"  # clear | consultation | unassessed
    note: str = ""


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return (slug[:48].strip("-") or "case")


def parse_reference(text: str) -> CaseReference:
    """Turn ``VHR S766``, ``AUCHD 12345`` or a plain name into a reference."""
    raw = " ".join(str(text or "").split())
    if not raw:
        raise ValueError("empty case reference")
    match = _VHR_RE.match(raw)
    if match:
        number = match.group(1)
        return CaseReference(
            raw=raw,
            kind="vhr",
            identifier=f"S{number}",
            title=f"VHR S{number}",
            record_url=f"{VHR_BASE}/{number}",
            access_note=(
                "The Victorian Heritage Database blocks automated fetch. "
                "Open the record URL in a browser and copy the record details by hand."
            ),
        )
    match = _AUCHD_RE.match(raw)
    if match:
        number = match.group(1)
        return CaseReference(
            raw=raw,
            kind="auchd",
            identifier=f"AUCHD {number}",
            title=f"AUCHD {number}",
            record_url=AUCHD_PAGE,
            access_note=(
                "The Australasian Underwater Cultural Heritage Database is a dynamic "
                "search interface. Search for the id, then copy the record details by hand."
            ),
        )
    return CaseReference(
        raw=raw,
        kind="name",
        identifier=raw,
        title=raw,
        record_url=None,
        access_note="No register URL was inferred. Add the record URL when you find it.",
    )


def next_case_number(cases_dir: Path) -> int:
    numbers = [
        int(path.name[:3])
        for path in Path(cases_dir).iterdir()
        if path.is_dir() and re.match(r"^\d{3}-", path.name)
    ]
    return max(numbers, default=-1) + 1


def _csv_header(fields: tuple[str, ...]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer).writerow(fields)
    return buffer.getvalue()


def _gate_text(gate: str) -> str:
    if gate == "consultation":
        return (
            "**CONSULTATION REQUIRED.** The intake answer says the material may involve\n"
            "Aboriginal or Torres Strait Islander cultural heritage, language, songlines,\n"
            "sacred sites, human remains, or Indigenous data. Stop beyond public\n"
            "bibliographic scoping. Seek direction from the appropriate Traditional\n"
            "Owners or custodians and the relevant authority."
        )
    if gate == "clear":
        return (
            "Answered NO at intake. No Indigenous heritage, human remains, or Indigenous\n"
            "data is known to be involved. Re-answer immediately if that changes."
        )
    return (
        "**UNASSESSED.** No answer was recorded. Public bibliographic scoping only\n"
        "until the gate is answered. If the case involves Aboriginal or Torres Strait\n"
        "Islander cultural heritage, language, songlines, sacred sites, human remains,\n"
        "or Indigenous data, stop and write CONSULTATION REQUIRED."
    )


def _kind_line(kind: str) -> str:
    return {
        "wreck-matching": "Wreck matching: a loss report against register candidates.",
        "drift-feasibility": "Drift feasibility: where an object could have gone.",
        "other": "Other: state the physical or archival question in your own words.",
    }.get(kind, kind)


def intake_documents(
    reference: CaseReference,
    answers: IntakeAnswers,
    case_name: str,
    today: str,
) -> dict[str, str]:
    """Build the intake files. No source is invented and no coordinate is guessed."""
    number = case_name[:3]
    url = reference.record_url or "not yet known"
    event_date = answers.event_date or "unknown"
    reference_point = answers.reference_point or "unknown"
    note = answers.note or "none"
    documents: dict[str, str] = {}

    documents["claim.md"] = f"""# Case {number} · {answers.title}

> **INTAKE.** Created by the wizard on {today}. This case has no verified
> sources yet. No wreck has been identified, located or solved.

## Question

Can the site or loss behind **{reference.identifier}** be matched to at most one
documented candidate, and can every other candidate be excluded by date, type,
size, cargo or position?

## What the reference establishes

- Reference: `{reference.raw}`
- Record to retrieve: {url}
- {reference.access_note}
- A register listing is a lead, not proof.

## Known at intake

- Case kind: {_kind_line(answers.kind)}
- Event date: {event_date}
- Reference point: {reference_point}
- Note: {note}

## Not yet known

- The register's location text, history, dimensions and date lost.
- A verbatim loss report with a locator.
- A dated magnetic declination for any bearing reconstruction.
- A candidate shortlist with source ids.

## Heritage gate

{_gate_text(answers.heritage_gate)}

## What would count as progress

- A verbatim register record with a locator.
- A verbatim loss report with a locator.
- A shortlist of candidates with public positions only.
- A reconstruction with a sourced declination and an uncertainty sector.
- A Sceptic pass on the leading candidate.
"""

    documents["research-trail.md"] = f"""# Research trail · Case {number}

1. **Intake ({today}).** The wizard created this case from `{reference.raw}`.
   - Record URL: {url}
   - {reference.access_note}
   - Copy the title, location text, date lost, vessel details, dimensions,
     history and register number into `sources.csv` with a verbatim quote and
     a locator.
2. **Find the loss report.** Search Trove and the state library or archive.
   Record the article id, page, date and locator. Quote verbatim.
3. **Establish the conventions.** Is the bearing compass, magnetic or true?
   Are the miles nautical or statute? Which point is the reference?
4. **Find the declination.** Use a published historical value or a documented
   geomagnetic model for the date and place. Record its source and uncertainty.
5. **Shortlist candidates.** Import a register export. Public positions only in
   `candidates.csv`; precise positions stay in a private file.
6. **Reconstruct and rank.** Fill `case-config.json` with the observation,
   declination and weights. Add a `type` (e.g. wreck-matching) to
   `case-config.json` when inputs are machine-readable.
7. **Sceptic pass.** Attack the leading candidate before believing it.
8. **Heritage referral.** Refer any precise location to the relevant authority
   before public release.
9. **Verify.** Run the tests and the verifier.

## Open search questions

- Which register holds the authoritative record for this reference?
- Which loss reports name this area and period?
- Are the register fields independent, or copied from one another?
- Is any Aboriginal or Torres Strait Islander cultural heritage in scope?
"""

    documents["hypotheses.md"] = f"""# Hypotheses · Case {number}

> **INTAKE.** No hypothesis has evidence yet. Status values are placeholders.

## H-001 · A register candidate matches

- **hypothesis_id:** H-001
- **statement:** At most one candidate is compatible with the loss report on
  date, type, size, cargo and reconstructed position.
- **supporting_sources:** None yet.
- **contradicting_sources:** None yet.
- **physical_requirements:** A dated declination source, a stated bearing
  convention, a candidate position and a defensible uncertainty sector.
- **test_that_could_falsify_it:** Two or more candidates survive every
  defensible assumption set, or the leading candidate's register date is after
  the loss.
- **status:** open

## H-002 · No register candidate matches

- **hypothesis_id:** H-002
- **statement:** The loss is offshore or unregistered, and no candidate
  describes it.
- **supporting_sources:** None yet.
- **contradicting_sources:** None yet.
- **physical_requirements:** The search area contains no surveyed candidate.
- **test_that_could_falsify_it:** An independent identifier tied to the loss.
- **status:** open

## H-003 · The report or register entry is unreliable

- **hypothesis_id:** H-003
- **statement:** The bearing, distance, date, reference point or register entry
  is a transcription or memory error, so no reconstruction is meaningful.
- **supporting_sources:** None yet.
- **contradicting_sources:** None yet.
- **physical_requirements:** An independent version of the report or a
  comparison with another vessel's position at the same time.
- **test_that_could_falsify_it:** A second independent source that gives the
  same bearing and distance, or a chart/light list proving the reference point
  was visible and correctly named.
- **status:** open
"""

    documents["assumptions-log.md"] = f"""# Assumptions log · Case {number}

> **INTAKE.** Values marked TBD must come from a source, not a guess.

| id | assumption | value | reason | sensitivity |
| --- | --- | --- | --- | --- |
| A-001 | Earth model | spherical great circle | harness default | to be assessed |
| A-002 | Bearing convention | TBD | must come from the report wording | to be assessed |
| A-003 | Distance unit | TBD | nautical or statute miles must be justified | to be assessed |
| A-004 | Declination at the event date | TBD, with source | never guess a magnetic value | to be assessed |
| A-005 | Register position datum | TBD | chart datum and rounding can shift a position | to be assessed |
| A-006 | Heritage gate | {answers.heritage_gate} | intake answer | re-check before field work |
| A-007 | Scoring weights | harness defaults | policy, not truth | test for rank stability |
"""

    documents["sources.csv"] = _csv_header(SOURCE_FIELDS)
    documents["candidates.csv"] = _csv_header(CANDIDATE_FIELDS)

    documents["results/README.md"] = (
        "# Results\n\nNo results yet. Generated files go here. Public outputs only;\n"
        "precise coordinates stay in a private, gitignored file.\n"
    )
    documents["figures/README.md"] = (
        "# Figures\n\nNo figures yet. Public maps use rounded coordinates and show\n"
        "search-priority areas, not single fixes.\n"
    )
    documents["verification/README.md"] = (
        "# Verification\n\nNo Sceptic report yet. The executable verifier is\n"
        "`methodology/verify.py` at the repository root.\n"
    )
    return documents


def create_case(
    reference: CaseReference,
    answers: IntakeAnswers,
    cases_dir: Path = CASES_DIR,
    today: str | None = None,
) -> Path:
    """Create a numbered case directory. Refuses to duplicate an existing slug."""
    cases_dir = Path(cases_dir)
    cases_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(reference.title)
    existing = sorted(cases_dir.glob(f"*-{slug}"))
    if existing:
        raise FileExistsError(
            f"case already exists: {existing[0].name}. Use --next to continue it."
        )
    number = next_case_number(cases_dir)
    case_name = f"{number:03d}-{slug}"
    case_dir = cases_dir / case_name
    case_dir.mkdir()
    stamp = today or date.today().isoformat()
    for relative, content in intake_documents(reference, answers, case_name, stamp).items():
        path = case_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return case_dir


def _case_type(case_dir: Path) -> str:
    """Return the case-config type, or "" when absent/unparseable."""
    config_path = Path(case_dir) / "case-config.json"
    if not config_path.is_file():
        return ""
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = config.get("type") if isinstance(config, dict) else None
    return value.strip() if isinstance(value, str) else ""


def _row_count(path: Path) -> int:
    if not path.is_file():
        return -1
    with path.open(newline="", encoding="utf-8") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def _consultation_required(claim_text: str) -> bool:
    """True only for a real gate marker, not an instruction that mentions it."""
    if "**CONSULTATION REQUIRED.**" in claim_text:
        return True
    return any(
        line.strip().strip("*# ").upper() == "CONSULTATION REQUIRED"
        for line in claim_text.splitlines()
    )


def _expected_ranked_path(case_dir: Path) -> str:
    """Ranked output a case of this type should produce (see ``src.types``)."""
    return RANKED_OUTPUT_BY_TYPE.get(_case_type(case_dir) or "", RANKED_OUTPUT_LEGACY[0])


def _expected_ranked_exists(case_dir: Path) -> bool:
    """True when this case already has its own ranked output."""
    declared = RANKED_OUTPUT_BY_TYPE.get(_case_type(case_dir) or "")
    if declared:
        return (case_dir / declared).is_file()
    return any((case_dir / name).is_file() for name in RANKED_OUTPUT_LEGACY)


def next_steps(case_dir: Path) -> list[str]:
    """Read a case and return the next concrete actions."""
    case_dir = Path(case_dir)
    steps: list[str] = []
    claim_path = case_dir / "claim.md"
    if claim_path.is_file() and _consultation_required(claim_path.read_text(encoding="utf-8")):
        steps.append(
            "STOP: consultation required. Do not research beyond public bibliographic scoping."
        )
    if _row_count(case_dir / "sources.csv") <= 0:
        steps.append(
            "Add the first source (register entry or loss report) to sources.csv "
            "with a verbatim quote and locator."
        )
    if _row_count(case_dir / "candidates.csv") <= 0:
        steps.append(
            "Add candidates from a register. Public positions only; precise positions stay private."
        )
    if not (case_dir / "case-config.json").is_file():
        steps.append(
            "Record the observation, dated declination and scoring weights in case-config.json."
        )
    if not _case_type(case_dir):
        steps.append(
            "Add case-config.json with a type (e.g. wreck-matching) "
            "when inputs are machine-readable."
        )
    if not _expected_ranked_exists(case_dir):
        steps.append(f"Run the case to produce {_expected_ranked_path(case_dir)}.")
    if not (case_dir / "verification" / "sceptic-report.md").is_file():
        steps.append("Run the Sceptic pass on the leading candidate (prompts/04-sceptic.md).")
    steps.append("Verify: python methodology/verify.py")
    return steps


def resolve_case(name: str, cases_dir: Path = CASES_DIR) -> Path:
    text = str(name or "").strip()
    if not text:
        raise ValueError("empty case name")
    cases_dir = Path(cases_dir).resolve()
    candidate = (cases_dir / text).resolve() if "/" not in text else Path(text).resolve()
    if candidate.parent != cases_dir or not candidate.is_dir():
        raise ValueError(f"unknown case: {name!r}")
    return candidate


def _ask(prompt: str, default: str, input_fn: Callable[[str], str]) -> str:
    suffix = f" [{default}]" if default else ""
    value = input_fn(f"{prompt}{suffix}: ").strip()
    return value or default


def _ask_yes_no(prompt: str, default: bool, input_fn: Callable[[str], str]) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        value = input_fn(f"{prompt} [{hint}] ").strip().lower()
        if not value:
            return default
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Answer y or n.")


def _ask_kind(input_fn: Callable[[str], str]) -> str:
    while True:
        value = input_fn(
            "Case kind: 1 wreck matching, 2 drift feasibility, 3 other [1]: "
        ).strip() or "1"
        if value in KINDS:
            return KINDS[value]
        print("Choose 1, 2 or 3.")


def ask_questions(
    reference: CaseReference,
    input_fn: Callable[[str], str],
    output: Callable[[str], None],
) -> IntakeAnswers | None:
    output(f"Reference: {reference.raw}")
    if reference.record_url:
        output(f"Record: {reference.record_url}")
    output(reference.access_note)
    output("")
    title = _ask("Working title", reference.title, input_fn)
    kind = _ask_kind(input_fn)
    event_date = _ask("Event or loss date (YYYY-MM-DD, blank if unknown)", "", input_fn)
    reference_point = _ask(
        "Reference point (headland or lighthouse, blank if unknown)", "", input_fn
    )
    consult = _ask_yes_no(
        "Does the material involve Aboriginal or Torres Strait Islander heritage, "
        "language, songlines, sacred sites, human remains, or Indigenous data",
        False,
        input_fn,
    )
    note = _ask("One-line note for the trail (optional)", "", input_fn)
    if not _ask_yes_no("Create the case", True, input_fn):
        return None
    return IntakeAnswers(
        title=title,
        kind=kind,
        event_date=event_date,
        reference_point=reference_point,
        heritage_gate="consultation" if consult else "clear",
        note=note,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.wizard",
        description="Start a case from a reference, or list the next steps for an existing case.",
    )
    parser.add_argument("reference", nargs="?", help="e.g. 'VHR S766', 'AUCHD 12345', or a name")
    parser.add_argument("--yes", action="store_true", help="create with defaults, ask nothing")
    parser.add_argument("--next", dest="next_case", metavar="CASE", help="show next steps for a case")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--note", default="", help="one-line note recorded in the case")
    return parser


def run(
    argv: list[str] | None = None,
    cases_dir: Path = CASES_DIR,
    input_fn: Callable[[str], str] = input,
    output: Callable[[str], None] = print,
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    if args.next_case:
        try:
            case = resolve_case(args.next_case, cases_dir)
        except ValueError as error:
            output(f"error: {error}")
            return 1
        steps = next_steps(case)
        if args.json:
            output(json.dumps({"case": case.name, "steps": steps}, indent=2))
        else:
            output(f"Case {case.name}")
            for step in steps:
                output(f"  - {step}")
        return 0

    if not args.reference:
        parser.error("a case reference is required (or use --next CASE)")

    try:
        reference = parse_reference(args.reference)
    except ValueError as error:
        output(f"error: {error}")
        return 1

    if args.yes:
        answers = IntakeAnswers(title=reference.title, note=args.note)
    else:
        answers = ask_questions(reference, input_fn, output)
        if answers is None:
            output("No changes.")
            return 0

    try:
        case_dir = create_case(reference, answers, cases_dir)
    except FileExistsError as error:
        output(f"error: {error}")
        return 1

    steps = next_steps(case_dir)
    if args.json:
        output(
            json.dumps(
                {
                    "case": case_dir.name,
                    "path": str(case_dir),
                    "reference": reference.raw,
                    "heritage_gate": answers.heritage_gate,
                    "steps": steps,
                },
                indent=2,
            )
        )
    else:
        output(f"Created {case_dir}")
        output("Next:")
        for step in steps:
            output(f"  - {step}")
    return 2 if answers.heritage_gate == "consultation" else 0


def main(argv: list[str] | None = None) -> int:
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
