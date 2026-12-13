# Casebook

The casebook tracks every investigation. Case 000 is synthetic. Case 001 is a
pilot template with no evidence yet. No real wreck has been identified, located
or solved by this repository.

The platform is not limited to Australia. The pilot assessment below is a
worked example using Australian wreck-matching directions. The scoring axes
apply to any region.

## Status

| case | title | status | claim |
| --- | --- | --- | --- |
| 000 | Synthetic test case | Complete (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 001 | Real pilot template | Not started | Open question only; no identification claim |
| 002 | Synthetic drift reconstruction | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 003 | Synthetic aviation loss | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 004 | Bass Strait register-loss matching | Scoping; no evidence yet | Open question only; no identification claim |
| 005 | Synthetic identity resolution | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 006 | Synthetic dating and provenance | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 007 | Synthetic overland expedition | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 008 | Synthetic event reconstruction | Pipeline-proven (synthetic) | **SYNTHETIC - NOT A REAL CLAIM** |
| 009 | The Mahogany Ship (Warrnambool, Victoria) | Contested (L4); no site, no identification | Open question; the run dates the finds and refutes one account, it does not name a vessel |

## Case 009 · The Mahogany Ship

The first real case at L4. The question is split on purpose: the runner dates the
five items that make up the record, and the prose weighs the eight candidate
identities. The dated result is unglamorous and useful — no recovered
find can be dated from the cited records, no interval requires a pre-settlement
origin, and one witness account (Donnelly, 1901) is inconsistent with its own
timeline. The identity the evidence does not exclude is a vessel built ashore by
escaped convicts after they took the schooner *Unity* in 1813, which predicts a
standingway under the dunes and remains untested.

Two of the case's fifteen rows reach it through one encyclopaedia paragraph; they
are the oldest claims in the record and the weakest sourced. Retrieving the 1847
newspaper column and the 1841 Tyers journal entry is the next step. See
`cases/009-mahogany-ship/README.md` and its sceptic report.

The whole case reads as one self-contained page:
`cases/009-mahogany-ship/results/case-report.html`, regenerated with
`python -m src.case_report 009-mahogany-ship --control`
`methodology/mahogany-locus-control.md`.

A companion control turns the one reported distance into a sector, and the
public figure for it is `cases/009-mahogany-ship/figures/mahogany_sector.svg`
(`python methodology/mahogany_sector_map.py`): two statute miles from
Warrnambool toward Belfast puts the 1847 wreck about 1.7 km west of Levys Point,
with a 1.4 km radius, in the stretch later work favours. The
geomagnetic step of that method cannot run on this record: no account gives a
compass bearing, and IGRF starts in 1900. See
`methodology/mahogany-locus-control.md`.

## Pilot direction assessment

Three directions were scored 1-5 on five axes. **All axes are scored so that 5
is most favourable for a bounded, reproducible pilot.** For heritage-sensitivity
risk, 5 means the lowest sensitivity and consultation burden, 1 the highest.

| direction | boundedness | data availability | falsifiability | physical reconstructability | heritage-sensitivity risk | total |
| --- | --- | --- | --- | --- | --- | --- |
| A. Bass Strait / coastal NSW wreck matching | 5 | 4 | 5 | 3 | 3 | **20** |
| B. SS Koombana (1912) drift feasibility | 3 | 3 | 4 | 5 | 4 | 19 |
| C. Harold Holt (1967) Cheviot Beach drift consistency | 2 | 3 | 3 | 4 | 2 | 14 |

### A. Matching unidentified shipwrecks in Bass Strait / coastal NSW against registers and Trove loss reports

- **Boundedness 5.** The candidate set is a finite register list. A loss report
  narrows it by date, type, size and reported bearing.
- **Data availability 4.** The Australian National Maritime Museum register,
  state heritage registers and Trove are public. Some register fields are
  incomplete or copied between entries.
- **Falsifiability 5.** A candidate can be killed by a later loss date, an
  incompatible type or size, or a position outside every defensible
  uncertainty sector.
- **Physical reconstructability 3.** Many reports give a bearing and distance
  from a headland, but some give only "off the coast". Declination, rounding and
  the bearing convention must be handled explicitly.
- **Heritage-sensitivity risk 3.** Wrecks over 75 years old may be protected.
  Some sites are war graves or have Aboriginal cultural heritage nearby.
  Precise coordinates must be referred to the authority and withheld.

### B. SS Koombana (1912) drift feasibility using March 1912 weather/current reconstruction

- **Boundedness 3.** One vessel and one loss date, but a very large search area
  and many unlocated debris reports.
- **Data availability 3.** Trove has rich contemporary coverage. Historical
  weather fields exist (20th Century Reanalysis), but marine current and wind
  fields for 1912 are uncertain.
- **Falsifiability 4.** A drift reconstruction can be inconsistent with dated
  debris sightings, but "consistent" is weaker than a candidate match.
- **Physical reconstructability 5.** This is the best case for the drift and
  sensitivity machinery: cyclone winds, leeway, and a large possible area.
- **Heritage-sensitivity risk 4.** No site is identified; the main sensitivity is
  the loss of life. Human-remains work would need explicit care.

### C. Harold Holt (1967) Cheviot Beach drift consistency check

- **Boundedness 2.** The question is not a wreck-matching problem and has a
  wide range of non-drifting explanations.
- **Data availability 3.** Contemporary weather and tide records exist, but
  the swimmer's exact entry point and time are uncertain.
- **Falsifiability 3.** A drift model can be consistent or inconsistent, but it
  cannot establish what happened.
- **Physical reconstructability 4.** Surface drift for a swimmer is more
  parameter-dependent than for a vessel.
- **Heritage-sensitivity risk 2.** A recent death with living family, public
  speculation, and no wreck to identify. High care required.

## Recommendation: pilot A

Start with direction A: a bounded wreck-matching case in Bass Strait or coastal
NSW. It best fits the Vetamore-style pipeline (dated bearing and distance from a
headland, then register candidates ranked with a visible score), has a finite
candidate set, and produces a claim that evidence can kill. Its weakest axis is
physical reconstruction, which the uncertainty sector and declination handling
are designed for.

Direction B is a strong second and should follow once the drift module has real
weather imports. Direction C is not recommended as a first pilot: it is less
bounded, less falsifiable, and more sensitive to a living family's grief.

**What would change this recommendation:** if the chosen A case turns out to
have no register positions (only a name and date), the boundedness advantage
falls, and B becomes the better first pilot for the drift machinery.

## How to start a case

```sh
python -m src.wizard "VHR S766"        # questions
python -m src.wizard "VHR S766" --yes  # no questions
python -m src.wizard --next 002-vhr-s766
```

The wizard creates the numbered case, records the register URL and open
questions, and writes header-only source and candidate tables. It never invents
a source or a coordinate. If it reports `CONSULTATION REQUIRED`, stop.

To start by hand, copy `cases/001-pilot-template` to a new numbered directory,
state the narrowest testable claim in `claim.md`, and write the falsifiers
before searching.
