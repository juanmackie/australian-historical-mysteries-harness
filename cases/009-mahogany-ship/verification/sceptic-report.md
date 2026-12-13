# Sceptic report · Case 009 (The Mahogany Ship)

Adversarial pass on `claim.md`, `hypotheses.md` and `results/dating_ranked.csv`.
The role is to attack, not to add support. Every finding below names what would
follow if it were accepted, and what would overturn it.

## S-01 · The rank column is a trap, and this case's top row is not its best evidence

The runner orders items by interval width, narrowest first. `ART-AMPHORA` ranks
first because one pottery report bounds it to a 19th-century type, not because the
amphora is the strongest witness. `ART-ALLEGED-TIMBERS` ranks third while being
the only item that speaks to the material origin of a wreck at all. Read the
`feasible` column and the named constraints; ignore the rank.

**Overturned by:** nothing. This is a property of the metric. It is why the claim
states the rank is not a verdict before the numbers appear.

## S-02 · Three of the four feasible intervals are unconstrained, and their lower bound is the case's own choice

`ART-ALLEGED-TIMBERS` at [1522, 1980] and `ART-WHITE-OAK` at [1522, 2000] are not
measurements. Their 1522 start is the earliest wreck origin in the literature, set
as `default_range` in `case-config.json`; it means "the study window opens here",
not "possibly 1522". A reader who takes [1522, 1980] as a 16th-century hint has
been misled by an artefact of the case's own bounds.

The honest reading of the run is the opposite of dramatic: **the cited records
cannot date any alleged wreck timber at all**, and the only finds that can be
bounded are the amphora (19th century) and the compass (before 1841).

**Overturned by:** a dated museum catalogue, a radiocarbon result, or a
conservation report for the three pieces, any of which would replace a bound with
a measurement.

## S-03 · The one contradiction rests on a single researcher, quoted second-hand

`DOC-DONNELLY-1901` is infeasible only because of `terminus_ante_quem 1843
[SRC-JF01]`, and that 1843 date comes from one online article by a local
genealogist. The article is careful and footnoted, and it is corroborated for the
neighbouring year by Donnelly's own 1881 statement that he joined the whaling party
in 1842 [S:SRC-JF02]. But corroboration of 1842 is not corroboration of 1843, and
this session did not read the Port Fairy record behind the claim.

If the 1843 bound is dropped, the item becomes [1901, 1901] and feasible, and the
run contains no contradiction at all. The case's most striking output is therefore
the most fragile one. It should be read as "one researcher dates this account out
of its own timeline", not as "the investigator was proved to have lied".

**Overturned by:** the arrival record itself, or a document placing Donnelly in the
district before 1842.

## S-04 · Two of the fifteen sources share one intermediary

`SRC-PG47` and `SRC-TY41` both reach this case through the same Wikipedia article,
and both quote records that this session did not open: the 1847 Portland Guardian
column and Tyers' 1841 journal. The maturity check's independence proxy (two
distinct `observer_or_publication` values) passes; that is a naming test, not an
independence test. The two rows are not independent of each other, and neither is
independent of Wikipedia.

They are also the two oldest claims in the case, and the 1847 report carries the
only distance in the whole record. The case's earliest dated anchor is its least
verified one.

**Overturned by:** a Trove scan of the 29 October 1847 column and the Tyers journal
manuscript, with wordings that match or correct the quoted text.

## S-05 · The three-wreck conclusion is one historian's classification

`SRC-MS02` is a good argument, but its evidence is a table in which Johns groups
about forty recollections into "in the sea", "on the beach" and "in the dunes".
Many entries are his own one-line abstracts of letters and interviews, collected by
Archibald in 1890 and by Cleverdon and McCrae in 1909-11, and recorded by
observers who were recalling events forty to fifty years earlier. Grouping depends
on how each abstract is worded. One misclassified recollection moves a wreck
between groups, and enough of them would collapse the argument for more than one
wreck.

The stronger half of the argument is the independent testimony of neighbours
(McGrath, Stephens, Crowe) that there was more than one wreck in the area at the
time. That half is quoted at second hand in the same paragraph and deserves its own
source rows.

**Overturned by:** the Archibald and Cleverdon manuscripts read directly, and a
re-classification that produces one consistent group.

## S-06 · The material elimination leans on pieces whose provenance is admitted to be uncertain

`SRC-MS04` identifies three pieces as Australian timbers, then says in the same
paragraph that the provenance of the later pieces "is uncertain, so we cannot place
too much reliance on the above findings". H-003 therefore does more work than its
evidence supports if it is stated as "the wreck was Australian-built". The claims
that survive without provenance are the *descriptions* — Mason, Osburne and Kell
denying any resemblance to a Spanish or Portuguese ship [S:SRC-MS03] — and the
fact that no observer reported European oak, iron fastenings or raised castles.

**Overturned by:** any one piece of wreck timber with a documented chain of
custody, whatever genus it turns out to be.

## S-07 · The Halladale attribution was deliberately not encoded, and that flatters the case

Johns calls the Falls of Halladale a "likely source" for the 2000 white oak slab.
Had that been encoded as `terminus_post_quem 1908`, the slab's interval would be
[1908, 2000] and the Portuguese reading of the slab would be dead. This case left
it out because "likely" is not a bound, and because encoding it would have tuned
the model to the conclusion. The cost of that honesty is that the run still shows a
[1522, 2000] interval for a piece of flotsam that most likely arrived after 1908.

**Overturned by:** a manifest or shipping record tying an oak cargo to that stretch
of coast, which would justify the bound properly.

## S-08 · The survivor is the hypothesis of the compiler

H-004 is attributed to Johns, and Johns is also the compiler of Table 1 and of the
material survey. A case that tests his hypothesis against his own evidence table
has a self-confirming structure, however honest the author. H-004 is also hard to
falsify in practice: it predicts a standingway under the dunes, and nobody may dig
without a permit, so its prediction cannot be checked by this project at all.

Absence of contradiction is not support. H-004's status says so, and any summary of
this case that calls it "the leading explanation" has upgraded it beyond its
evidence.

**Overturned by:** a permit-holder's survey; or a record placing the Unity
elsewhere after 1813; or European timber with Iberian fastenings under the dunes.

## S-09 · One published theory is tested on material grounds only

The Chinese-junk theory includes a claim about Indigenous oral tradition. That
claim is outside this case's scope by decision, not by refutation, and the theory
is therefore judged here only on timbers and descriptions. That is an incomplete
test and should be stated as one. Revisiting it requires consultation with the
Peek Whurrong and Gunditjmara custodians, which this case does not do.

## S-10 · What this case is, stripped of its framing

A dated-interval table in which four finds are bounded only by the case's own study
window, one find is bounded by a pottery report, one by a surveyor's entry that was
not read at source, and one account is shown inconsistent by a single researcher's
dating. Plus a prose argument, with falsifiers, that the most likely survivor is a
convict-built vessel from 1813 and that no find requires a pre-settlement origin.

That is a defensible research position. It is not a solution, it identifies no
vessel, and it gives no one a place to dig.

## S-11 · The new 1847 sector is smaller than its own reference error

H-007 rests on a reconstruction whose radius is 1.4 km, but whose reference
point is the modern Warrnambool administrative centre. The 1847 column reported
a wreck two miles from a settlement that stood at the Merri mouth, and the choice
between the two Warrnambools moves the sector by about a kilometre, before any
error in the direction is counted. The distance from the sector centre to Levys
Point (1.7 km) is therefore the same order as the error in the reference, so the
result should be read as "the Armstrong Bay stretch", not "1.7 km west of Levys
Point". The number is not wrong; it is more precise than the input allows.

Two further weaknesses belong to the same finding. The direction is the modern
coast bearing from Warrnambool to Belfast, used as a stand-in for "the Belfast
side", which is a place description and not a bearing at all. And the conversion
from "about two miles" to a distance assumes statute miles, which the control
tests but cannot settle from the record.

**Overturned by:** a historical plan or parish map fixing the 1847 settlement and
the landmarks the transits name; a primary version of the 1847 column that names
a reference point; or a shown convention that the colonial press used nautical
miles for coastal distances. Any of these would move the sector by about a
kilometre, which is the scale at which this finding lives.
