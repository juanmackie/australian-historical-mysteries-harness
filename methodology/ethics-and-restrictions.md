# Ethics, heritage, and restrictions

This is a research harness, not legal advice and not an authority on heritage
law. Get advice from the relevant government agency and, where Indigenous
heritage is involved, from the Traditional Owners or custodians.

Heritage law is jurisdictional. The general rules come first below, then notes
for Australia as the first jurisdiction. Replace or add jurisdictional notes
for another country before field work.

## Underwater cultural heritage

- Australia's Underwater Cultural Heritage Act 2018 is the Commonwealth law
  for underwater cultural heritage. Read it on <https://www.legislation.gov.au/>
  and check the current guidance from the responsible department
  (<https://www.dcceew.gov.au/>).
- Wrecks and related artefacts that are 75 years or older may be protected.
  Other categories, such as aircraft and declared articles, have their own
  rules.
- Do not disturb, salvage, dive on, or loot a site. This repository contains no
  instructions for those actions and must not add them.
- A permit may be required even for an archaeological survey. Refer the
  question to the responsible authority before any field work.

## State and territory heritage registers

- State heritage laws can add protection and permit conditions. Check the
  register for the state where a site lies.
- Register positions are often sensitive. Treat them as restricted even when
  the register itself is public.

## Aboriginal cultural heritage and Indigenous data sovereignty

- If a case involves Aboriginal or Torres Strait Islander cultural heritage,
  language, songlines, sacred sites, human remains, or Indigenous data, mark
  the case `CONSULTATION REQUIRED` and stop beyond public bibliographic
  scoping.
- Work only with the appropriate Traditional Owners or custodians, and follow
  their protocols and any legal requirements.
- Follow the AIATSIS Code of Ethics for Aboriginal and Torres Strait Islander
  Research (<https://aiatsis.gov.au/>) and the CARE Principles for Indigenous
  Data Governance (<https://www.gida-global.org/care>).
- Do not record cultural knowledge, site details, or community data in this
  repository without free, prior, informed consent and an agreed data plan.
- Public bibliographic scoping means reading published catalogues and public
  indexes. It does not mean collecting community knowledge to "fill a gap".

## War graves and human remains

- Wrecks may be war graves or contain human remains. Do not approach, map in
  detail, or publish positions of such sites.
- Follow the policy of the relevant navy or defence authority and the
  Commonwealth War Graves Commission where they apply.

## Precise coordinates

- Precise wreck or heritage coordinates belong only in a gitignored private
  file (`private/`, `*private*.csv`, `*restricted*.csv`).
- Before any public release, refer the precise location to the relevant
  heritage authority and follow their guidance.
- Public outputs use rounded coordinates: two decimal places for a search area
  (about 1 km), one decimal place or withheld for a vulnerable wreck.
  `src.geo_output.assert_public_safe` enforces the redaction rule.
- Never put precise coordinates in an issue, commit message, prompt, or figure.

## Data and sources

- Keep raw downloads under `cache/` or `raw/` (gitignored).
- Record rights and access notes for every source.
- Do not commit restricted archive images, personal information, or API keys.
- `TROVE_API_KEY` is read from the environment or `.env`. Never commit it.

## Model outputs

A reconstructed position, a score, or a drift track is a **search-priority
hypothesis**. It is not a discovery. Do not describe a candidate as identified
without an independent physical or archival identifier.

## Consultation flag

```text
CONSULTATION REQUIRED
Reason: material may involve Aboriginal or Torres Strait Islander cultural
heritage, language, songlines, sacred sites, human remains, or Indigenous data.
Action: stop beyond public bibliographic scoping. Seek direction from the
appropriate Traditional Owners or custodians and the relevant authority.
```
