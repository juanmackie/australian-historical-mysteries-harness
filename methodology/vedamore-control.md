# Bearing-reconstruction control: SS Vedamore, 7 February 1917

A control, not a case. It exercises the reconstruction code on one real loss
that has both a prose description and a recorded position, and it records what
that comparison can and cannot show. It ranks no candidates, identifies no
wreck, and publishes no new position.

Run it with `python methodology/vedamore_control.py`. Exit status 0 means the
finding below still holds; exit status 1 means some convention now reproduces
the recorded position and this note must be rewritten.

## Why a control

Every case in this repository is synthetic or scoping-only. Nothing yet showed
that `src/navigation.py` reproduces a real, independently published position.
The SS Vedamore record supplies two independent things about one loss: a
description with a distance ("20 miles west of Fastnet Rock") and a position
(51.17N 10.03W). They should agree under some stated convention.

## Inputs

| input | value | source |
| --- | --- | --- |
| Vessel and loss | SS Vedamore, Harland & Wolff 298, 6,329 grt, torpedoed by U-85 on 7 February 1917 on passage Baltimore to Liverpool | theyard.info, which credits wrecksite.eu; maritimequest.com gives the same date and submarine |
| Recorded position | 51.17N 10.03W, described on the same page as "20 miles west of Fastnet Rock" | theyard.info |
| Reference point | Fastnet Rock, 51.39328N 9.60494W | Wikipedia, "Fastnet Lighthouse" |
| Reported direction and distance | due west, 20 miles; the mile is not stated as nautical or statute | theyard.info |
| Declination | −19.31° at Fastnet Rock on 1917-02-07, ±0.5° | IGRF-14 evaluated with ppigrf 2.2.0 (MIT), 2026-12-13 |
| Reading uncertainty | ±5° bearing, ±1 nautical mile distance | this control's stated assumption, not a source value |

## The declination value and its checks

- IGRF-14 coefficients, interpolated between the 1915 and 1920 epochs for
  1917-02-07 (the model covers 1900 onwards; ppigrf 2.2.0).
- The same value to three decimals with the IGRF-13 coefficient set, and with
  the expansion truncated at degree 10, so the value is not sensitive to the
  model version or to the high-degree terms at this place and epoch.
- Implementation checks against published values: London 1900-01-01 −16.51°,
  London 2020-01-01 +0.03°, Melbourne 2020-01-01 +11.71°.
- Not a runtime dependency. The value is a recorded input; no coefficients and
  no library are bundled, and `requirements.txt` is unchanged.
- The ±0.5° is a stated allowance for epoch interpolation, not a measured error.

## Result

```text
SS Vedamore control - reported '20 miles west of Fastnet Rock'
reference point      Fastnet Rock 51.39328, -9.60494
recorded position    51.17N 10.03W
record relative to   bearing 230.1 deg, distance 20.8 nm
declination 1917     -19.31 deg (+-0.50), true = magnetic + D
a magnetic 270 deg reads as 250.69 deg true

bearing  unit      reconstructed      true brg  err nm  radius
--------------------------------------------------------------
true     nautical   51.392N  10.139W    270.0 deg    13.9     2.7
true     statute    51.392N  10.069W    270.0 deg    13.4     2.5
magnetic nautical   51.282N  10.108W    250.7 deg     7.3     2.9
magnetic statute    51.297N  10.042W    250.7 deg     7.6     2.7

RESULT: no convention reproduces the recorded position within its own uncertainty. Closest is the magnetic/nautical reading at 7.3 nm (radius 2.9 nm).
The recorded position lies south-west of Fastnet, so 'west' in the prose is a coarse description, not a bearing.
```

## Reading

1. **"West" is a description, not a bearing.** The recorded position lies at a
   bearing of 230.1° and 20.8 nm from Fastnet, that is south-west. Read
   literally as 270°, the reconstruction lands 13.9 nm away by the nautical
   convention and 13.4 nm by the statute convention, five times its own radius.
2. **The convention test discriminates, and the declination matters.** A
   magnetic "west" is 250.7° true and halves the error to 7.3-7.6 nm. A prose
   direction that looks true is not safely assumed to be true.
3. **No convention reproduces the record.** The smallest gap is 7.3 nm against a
   2.9 nm radius, so this is not a rounding effect. Either the recorded position
   comes from a fuller report than the prose, or one of the two is wrong. This
   control cannot say which.
4. **Consequence for the upstream claim.** Attributing this loss to a surveyed
   wreck needs the full report and the wreck catalogue. A ranking built on the
   prose description alone would rank candidates against a position the
   description does not support.

## What would change the finding

The primary report (both lighthouse constraints), the Admiralty loss list, or
U-85's war diary. Any of them would replace a description with a fix; if a
convention then lands inside its radius, the script exits 1.

## Limits

- The recorded position is read from a web page that credits another site. It
  was not sighted on a chart or a survey.
- The reference coordinates are rounded to five decimals from a wiki record.
- One codebase produced the 1917 field value. Two coefficient sets agree, but
  they share that implementation.
