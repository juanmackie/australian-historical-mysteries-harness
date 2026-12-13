# Upstream audit

Date of audit: 2026-12-12.

Purpose: record what the upstream projects do, which ideas can be reused for a
general mystery-solving harness, the licence position, and what must not be
copied. This audit is about concepts and provenance. No upstream code is bundled in
this repository. Australia is the first regional example.

## Sources inspected

| Source | How inspected | Revision |
| --- | --- | --- |
| <https://github.com/byrohan/Vetamore> | Cloned and read locally | `4c0c9f41228f1bb76d35c0c925cd0fcc4a3e461d` (2026-12-11) |
| <https://github.com/byrohan/historical-findings-r1> | Cloned and read locally | `df7e0e7245918e5d961632c9a98c11543b434a16` (2026-11-28) |
| <https://x.com/byrohanphilip> | Profile returns HTTP 403; one post read through X's public embed endpoint | Not a code repository; no revision |

The profile page could not be read directly. The public embed endpoint
(`publish.twitter.com/oembed`) returns one post's text and date without
authentication. Public search mirrors describe the account as the personal
profile of Rohan Philip (EECS and business, UC Berkeley M.E.T.), covering AI
products and research posts. A social profile is not a licensed code or data
source and is not evidence for any case.

## 1. Vetamore

### What it does

`Vetamore` reconstructs the 1917 loss position of SS *Vedamore* off Ireland from a
short telegram: "20 miles south Bull Rock, 20 miles west Fastnet". The pipeline:

1. Projects each bearing and distance from the two lighthouses under four
   conventions: true or 1917 magnetic north, nautical or statute miles.
2. Applies the 1917 geomagnetic declination at each light (IGRF coefficients,
   interpolated between the 1915 and 1920 epochs, using `ppigrf` and an independent
   numerical check of the potential).
3. Compares three position estimates: bearing-ray intersection, reciprocal bearings,
   and the midpoint of the two projected endpoints.
4. Ranks 608 surveyed wreck records from the Geological Survey Ireland catalogue by
   distance to each estimate.
5. Compares the 2021 sonar footprint with the vessel's registered length and beam,
   and compares salvage positions in the UK Hydrographic Office history.
6. Withholds precise site coordinates and publishes only distances.

The code is organised as small modules: `fetch.py`, `inventories.py`, `losses.py`,
`navigation.py`, `seabed.py`, `figures.py`, `grids.py`, `contact.py`, `run.py`, plus
unit tests. `results/sources.sha256` records downloaded input digests and downloaded
files live in an ignored `cache/`.

### Ideas reusable for a general mystery platform

Reimplement these ideas in our own code and credit the method:

- Treat a historical bearing as **compass-relative** until a dated declination is
  applied at the right place and date. In Australia declination is often east, so the
  sign convention must be explicit (`true = magnetic + east declination`).
- Carry **multiple reconstruction modes** (ray intersection, reciprocal bearing,
  endpoint midpoint) instead of trusting one. Report their spread.
- Test **unit and convention ambiguity** (nautical versus statute miles, true versus
  magnetic, rounding of the reported bearing).
- Rank candidates by **distance plus compatible physical attributes**, and state that
  attributes used to select a candidate cannot later count as independent
  confirmation.
- Keep precise wreck coordinates **out of public outputs**; publish distances and
  redacted positions instead.
- Record **input checksums** and keep raw downloads outside the tracked tree.
- Show **sensitivity to rounding** in the original observation.

### Regional adaptations (Australia first)

- Use a southern-hemisphere declination sign convention and a dated model
  (IGRF/GUFM1) with the value and its uncertainty recorded as a source-backed
  parameter.
- Reference Australian headlands and lighthouses from public lists.
- Draw candidates from the Australian National Maritime Museum register and state
  heritage registers, and loss reports from Trove.
- Use Australian coastal wind, current, tide and seabed data for the drift module.

### Licence status

- No `LICENSE`, `COPYING` or licence statement is present in the repository.
- `analysis/README.md` says "Research use only".
- Absent a licence grant, the default is **all rights reserved**. Do not copy code,
  prose, figures or results tables.
- The README credits third-party material with its own terms: INFOMAR sonar and
  survey data (CC BY 4.0, Geological Survey Ireland and Marine Institute) and UK
  Hydrographic Office information (Open Government Licence v3.0). Those terms apply
  to those datasets, not to the repository code.

### What must not be copied

- Any source file, in whole or in part (`navigation.py`, `losses.py`,
  `inventories.py`, `run.py`, tests, and so on).
- README prose, figures, and the `results/*.csv` tables.
- Cached inventories, survey coordinates or any precise wreck position.
- The Vedamore conclusion presented as our own finding.

The underlying ideas may be reimplemented. Where a method follows Vetamore, this
repository credits the method in code comments and in
`methodology/source-credits.md`.

## 2. historical-findings-r1

### What it does

A collection of seven historical investigations (Titanic iceberg photographs,
Tutankhamun's dagger, a dodo voyage, a Niagara mummy, an Archimedes palimpsest page,
the Stonehenge core, and the snooze button), each with:

- a short claim and conclusion;
- a `research-trail.md` narrating the decisions from the initial observation to the
  records that tested it;
- numbered evidence files that quote the record and state its limits;
- reproduction code for cases that can be recomputed;
- `methodology/verify.py`, which re-runs the published numbers from a fresh checkout
  and prints PASS/FAIL;
- `methodology/source-credits.md` separating the author's analysis from the
  institutions' records;
- an explicit statement of the weakest remaining link.

The methodology README emphasises: locate the claim as printed; check that records
refer to the same thing; separate independent evidence from repeated testimony; try
an observation that could defeat the claim; trace prior findings; and state what
would change the verdict.

### Ideas reusable for a general mystery platform

- The **case directory contract**: claim, research trail, evidence, reproduction
  code, source credits, and limits.
- A **verifier that re-runs published numbers** rather than trusting the report.
- **Separating independent evidence from repetition** (for example, a museum label
  repeating a paper is not an independent measurement).
- **Falsification-first** case writing: name the observation that would defeat the
  leading explanation.
- **Prior-coverage tracing** and credit for earlier identifications.
- **Input manifests** with SHA-256 digests for facsimiles and downloads.
- The **research trail as a narrative of decisions**, not a bibliography.

### Regional adaptations (Australia first)

- Add a Sceptic pass that attacks datum errors, misread names and dates, chart
  datum changes, and alternative candidates.
- Add heritage and Indigenous-data gates before archival work goes beyond public
  bibliographic scoping.
- Extend the verifier to check coordinate redaction as well as arithmetic.

### Licence status

- No `LICENSE`, `COPYING` or licence statement is present in the repository.
- Default: **all rights reserved**. Do not copy code, prose, evidence files or
  figures.
- Bundled third-party material keeps its own terms: the Archimedes XML is CC BY 3.0
  (Owner of the Archimedes Palimpsest); Stonehenge profiles derive from a PLOS
  figure under CC BY 4.0; institutional images have their own credits.
- `methodology/verify.py` and the reproduce scripts are still the author's code and
  are not licensed for reuse.

### What must not be copied

- `methodology/verify.py`, `methodology/*.md`, any `findings/**/reproduce/*.py`, or
  the research-trail prose.
- Evidence files, images, facsimiles, or the bundled XML.
- The case conclusions presented as our own.

Reimplement the structure and the verification idea; do not copy the files.

## 3. X profile (`@byrohanphilip`)

- Not a code or data repository.
- Direct access is blocked (HTTP 403) without authentication, and the vendored
  fetcher receives a login shell. One post is readable through X's own public
  embed endpoint, which returns the text and date with no authentication.
- No licence applies to a personal social profile. No post text, image or
  personal detail is reproduced here; the claim below is paraphrased.
- Used here to identify the author of the two GitHub projects, and to record
  one public claim about the upstream method. It is not evidence for any case.

### Post of 2026-12-12 (status 2131592830904918460)

Retrieved 2026-12-13 through the public embed endpoint. Paraphrased: the author
says he used a tool called "astra 6.3" for about 2.5 hours to reconstruct the
geomagnetic field at the date of the SS Vedamore loss, and that this attributed
the loss to a surveyed wreck that has no name. The post does not claim that the
wreck's identity is proved; it includes a screenshot, which was not copied.

Independent check made for this audit, not taken from the post:

- **SS Vedamore.** Harland & Wolff ship 298, a cargo ship and cattle carrier
  launched 19 October 1895 and delivered 28 March 1896: 6,329 grt, 450 x 48 ft,
  official number 105378, registered Liverpool, owner Wm Johnston & Co.
  Torpedoed by U-85 on 7 February 1917 on passage Baltimore to Liverpool. The
  same page records the loss at 51.17N 10.03W, "20 miles west of Fastnet Rock"
  (theyard.info, crediting wrecksite.eu).
- **A second record disagrees on casualties.** The same date, submarine and
  place appear, with 24 dead rather than 26 (maritimequest.com), so the loss
  record itself is not settled.
- **The recorded position is consistent with the report Vetamore uses.** Under a
  spherical great-circle calculation with Fastnet Rock at 51.39N 9.60W and Bull
  Rock at 51.55N 10.25W (both approximate), 51.17N 10.03W is 20.7 nautical miles
  from Fastnet Rock and 24.3 from Bull Rock. That matches a two-constraint report
  such as "20 miles south Bull Rock, 20 miles west Fastnet", which is the report
  recorded in section 1. A reconstruction therefore has a documentary position to
  compare against. It cannot, by itself, name a wreck.

No case in this repository uses this loss. A future case would test
`src/vetamore.py` against that recorded position, with survey data under its own
licence, and would still publish a search-priority ranking rather than an
identification.

`methodology/vedamore-control.md` takes the first step of that test with no
extra data: it reconstructs the report under each bearing and mile convention
using the 1917 declination, and compares the result with the recorded position.
No convention reproduces it, so the prose description alone does not locate the
loss. The control supports no conclusion about the wreck.

## 4. Licence summary

| Upstream | Licence found | Reuse decision |
| --- | --- | --- |
| Vetamore | None; "Research use only" note | Concepts only. No code, prose, figures or results copied. Credit the method. |
| historical-findings-r1 | None | Concepts only. No code, prose or evidence copied. Credit the method. |
| X profile | Not applicable | One claim paraphrased for the audit; no text, image or personal detail reproduced. |
| INFOMAR / UKHO data referenced by Vetamore | CC BY 4.0 / OGL v3 | Not bundled. If used later, follow each dataset's terms. |
| Archimedes XML / PLOS figure referenced by historical-findings-r1 | CC BY 3.0 / CC BY 4.0 | Not bundled. If used later, follow each licence. |

## 5. What this repository does differently

- It is a **reusable harness**, not a single investigation.
- It separates evidence, inference, model assumptions and speculation in the data
  model.
- It makes **coordinate redaction** an executable check, not a promise.
- It includes a **drift and sensitivity** interface for Australian coastal work.
- It adds **heritage and Indigenous-data gates** that stop the workflow when
  consultation is required.
- Every real-world connector is an explicit stub or manual-import tool. No archival
  result is invented.

## 6. Method credit

The bearing-and-distance reconstruction approach follows the method demonstrated in
Vetamore (byrohan). The case-structure and independent-verification approach follows
historical-findings-r1 (byrohan). Both are credited in
`methodology/source-credits.md`. Any errors in this reimplementation are ours.
