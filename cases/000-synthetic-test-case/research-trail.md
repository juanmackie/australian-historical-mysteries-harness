# Research trail · Case 000 (SYNTHETIC)

> **SYNTHETIC - NOT A REAL CLAIM.** Every source and search below is invented.

The trail records decisions and open questions, not just sources.

1. **Restate the question.** Can a bearing-and-distance report be reconstructed,
   corrected for a dated declination, and compared with register candidates in a
   way another person can reproduce? This is a pipeline question, not a
   historical one.

2. **Invent a bounded report.** A barque is reported from a headland with a
   compass bearing and a distance [S:SRC-0001]. The case is deliberately small:
   one observation, one reference point, one dated declination.

3. **Attach a declination and its provenance.** The fictional almanac gives 8°30′
   East [S:SRC-0002]. The value is stored with its source, date and uncertainty.
   An unsourced declination is rejected by `Declination.__post_init__`.

4. **Reconstruct the position.** Magnetic 245° + 8.5° = true 253.5°. The
   destination is 18 nautical miles (33.336 km) from Cape Fictitious. With ±5°
   bearing, ±0.9 km distance and ±0.5° declination, the uncertainty radius is
   about 4.1 km and the polygon in `results/reconstruction.json` covers the
   bearing sector.

5. **Compare with fictional register candidates.** Five entries are invented.
   Alpha and Charlie are plausible; Bravo is a steamer with a much earlier date;
   Delta is dated 1913, after the loss; Echo is a small craft with no date, no
   cargo and no source id. The ranking must put Delta last and must not treat
   Echo's unknowns as a good match.

6. **Check the ranking's weak points.** Alpha and Charlie differ mostly on
   distance. If the bearing uncertainty were larger, or if the weights were
   changed, would the order change? This is recorded as an open question rather
   than answered by assertion.

7. **Model a short drift.** A synthetic wind/current series is imported and
   integrated for 12 hours from the reconstructed position. The endpoint is a
   search-priority area, not a location. Sensitivity runs vary start time,
   start position, wind factor and leeway fraction.

8. **Redact.** Public outputs carry rounded coordinates only. Precise register
   coordinates stay in the case's working table for this synthetic example. In a
   real case they would stay in a gitignored private file.

9. **Verify.** `methodology/verify.py` re-runs the case into a temporary
   directory, compares the published tables, validates sources and hashes, and
   scans public outputs for precise coordinate fields.

## Unresolved search questions

- How should a real report's bearing convention be established when the text
  says only "W.S.W."?
- Which Australian register fields are reliable enough to score, and which are
  copied from one another?
- What drift model is appropriate for the recommended real pilot?
- Which heritage authority should receive precise coordinates first?
