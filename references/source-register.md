# Source register

URLs checked 2026-12-12. This is a list of research entry points, not evidence.
Every actual record used in a case still needs a row in that case's `sources.csv`
with a verbatim quote, a locator, and rights notes.

**Regional coverage:** Australia is the first set (47 entries). The categories
below are generic. To add another region, add a section with the same columns, a
regional id prefix (for example `NZ-001`), and `region` set in
`source-register.csv`. The platform is not limited to Australia.

> A 403 status means the site blocked automated fetching. Open it in a browser.
> It does not mean the source is unavailable.

## How to use this register

1. Find the loss report first (Trove, then a state library or archive).
2. Choose a bounded candidate set from a wreck register (AUCHD, then the state list).
3. Keep precise register positions in a private file and refer to the authority before release.
4. Get a dated declination and chart datum for the reconstruction.
5. Stop if Indigenous cultural heritage enters the scope.

## URL status legend

| status | meaning |
| --- | --- |
| HTTP 200 | The URL answered during the audit. |
| HTTP 403 (automated fetch blocked) | The official site refused an automated request. Use a browser. |
| confirmed via search | The URL and content appeared in a search result; it was not fetched directly. |

## Newspapers, libraries and archives

Start here for the loss report and the institutional trail. Trove is the first newspaper stop; state archives hold the port and customs records.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-001 | Trove | <https://trove.nla.gov.au/> | Digitised Australian newspapers, gazettes, journals, archived websites, pictures and some archival collections from the National Library and partners. | Free web search. API access needs a Trove account and key. Status: HTTP 200. |
| RES-002 | Trove API documentation | <https://trove.nla.gov.au/about/create-something/using-api> | Trove API v3 guide, terms and key request process. | Free with a Trove account. Key goes in .env only. Status: confirmed via search. |
| RES-003 | Trove Data Guide (Tim Sherratt) | <https://wragge.github.io/trove-data-guide/> | Community guide to Trove data, the API and newspapers. | Free online. Status: confirmed via search. |
| RES-004 | National Library of Australia catalogue | <https://catalogue.nla.gov.au/> | Books, manuscripts, maps, microfilm and finding aids held by the NLA. | Free search; some items need a reader card. Status: HTTP 200. |
| RES-005 | National Archives of Australia RecordSearch | <https://www.naa.gov.au/help-your-research/getting-started/recordsearch-overview> | Commonwealth government records, series, agencies and item descriptions. | Free search; some records are digitised, others need a reading room. Status: confirmed via search. |
| RES-006 | State Library of New South Wales | <https://www.sl.nsw.gov.au/> | New South Wales manuscripts, newspapers, maps, pictures and shipping records. | Free search; reader card for some material. Status: HTTP 200. |
| RES-007 | State Library Victoria | <https://www.slv.vic.gov.au/> | Victorian manuscripts, newspapers, maps, pictures and maritime collections. | Free search; reader card for some material. Status: HTTP 200. |
| RES-008 | State Library of South Australia | <https://www.slsa.sa.gov.au/> | South Australian manuscripts, newspapers, maps and shipping records. | Free search; reader card for some material. Status: HTTP 200. |
| RES-009 | Libraries Tasmania (Tasmanian Archives) | <https://libraries.tas.gov.au/archive-heritage/> | Tasmanian government and community archives, newspapers, maps and photographs. | Free search; some records need a reading room. Status: HTTP 200. |
| RES-010 | State Library of Western Australia | <https://www.slwa.wa.gov.au/> | Western Australian manuscripts, newspapers, maps and maritime records. | Free search; automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-011 | State Library of Queensland | <https://www.slq.qld.gov.au/> | Queensland manuscripts, newspapers, maps and photographs. | Free search; automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-012 | NSW State Archives (Museums of History NSW) | <https://www.records.nsw.gov.au/> | New South Wales government archives and indexes. | Free search; some records need a reading room. Status: HTTP 200. |
| RES-013 | Public Record Office Victoria | <https://prov.vic.gov.au/> | Victorian government archives and finding aids. | Free search; some records need a reading room. Status: HTTP 200. |
| RES-014 | State Records Office of Western Australia | <https://www.wa.gov.au/organisation/state-records-office-of-western-australia> | Western Australian government archives. | Free search; reading room for originals. Status: HTTP 200. |
| RES-015 | Queensland State Archives | <https://www.archives.qld.gov.au/> | Queensland government archives. | Free search; reading room for originals. Status: HTTP 200. |
| RES-016 | State Records of South Australia | <https://www.archives.sa.gov.au/> | South Australian government archives. | Free search; reading room for originals. Status: HTTP 200. |
| RES-017 | Tasmanian Archives (Libraries Tasmania) | <https://libraries.tas.gov.au/archive-heritage/> | Tasmanian government and community archives. | Free search; reading room for originals. Status: HTTP 200. |

## Wreck registers and maritime heritage

Use these for the candidate shortlist. Never copy a precise position into a public file. Refer to the relevant authority before publishing one.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-018 | Australasian Underwater Cultural Heritage Database (AUCHD) | <https://www.dcceew.gov.au/parks-heritage/heritage/underwater-heritage/auchd> | National register of shipwrecks, sunken aircraft, other underwater heritage across Oceania and South-East Asia, and protected artefacts. | Free web search. Some fields and precise positions are sensitive. Status: HTTP 200. |
| RES-019 | ANMM collections (Maritime Archaeology) | <https://collections.sea.museum/en/search/*/objects?filter=department%3AMaritime+Archaeology> | National Maritime Collection objects, including archaeological material from wrecks such as the Dunbar collection. | Free online search; some records are not digitised. Status: confirmed via search. |
| RES-020 | Australian Register of Historic Vessels (ANMM) | <https://arhv.sea.museum/> | Register of significant surviving Australian vessels with identity, rig and dimensions. | Free online. Automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-021 | Heritage Victoria historic shipwrecks list | <http://vhd.heritage.vic.gov.au/vhd/heritage_shipwrecks> | List of Victorian historic shipwrecks (778 entries as listed on 9 December 2026). | Free online. HTTP only; automated HTTPS fetch failed. Status: HTTP 200. |
| RES-022 | NSW maritime heritage database | <https://www.environment.nsw.gov.au/topics/heritage/maritime-permits-notifications-database/maritime-heritage-database> | Shipwrecks, submerged aircraft and other maritime and underwater cultural heritage sites and relics in New South Wales. | Free online search. Status: HTTP 200. |
| RES-023 | WA Museum maritime archaeology databases | <https://museum.wa.gov.au/maritime-archaeology-db/wrecks/> | Western Australian shipwreck database with more than 1,650 recorded wrecks, including Batavia, SS Xantho and Zuytdorp. | Free online. Automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-024 | Queensland Heritage Register | <https://qhr.detsi.qld.gov.au/map> | Places entered in the Queensland Heritage Register, searchable by map and text. | Free online. Status: HTTP 200. |
| RES-025 | Queensland underwater heritage | <https://www.qld.gov.au/environment/land/heritage/archaeology/maritime> | Queensland guidance on underwater cultural heritage, protected zones, permits and wreck reporting. | Free online. Status: confirmed via search. |
| RES-026 | South Australian Register of Historic Shipwrecks | <https://www.environment.sa.gov.au/topics/heritage/maritime-heritage/register-of-historic-shipwrecks> | Register of all known South Australian shipwrecks and relics, including protection status. | Free online search. Status: confirmed via search. |
| RES-027 | Data SA shipwrecks dataset | <https://data.sa.gov.au/data/dataset/shipwrecks> | Machine-readable extract of the South Australian Shipwrecks Database. | Free download; check the dataset licence. Status: HTTP 200. |
| RES-028 | Australasian Institute for Maritime Archaeology (AIMA) | <https://www.aima-underwater.org.au/> | Maritime archaeology guidance, newsletters and links to the national database. | Free online. Status: HTTP 200. |
| RES-029 | Australian War Memorial | <https://www.awm.gov.au/> | Official histories, rolls of honour, photographs and defence records. | Free search; some collections need a request. Status: HTTP 200. |
| RES-030 | Commonwealth War Graves Commission | <https://www.cwgc.org/> | Commemoration records for Commonwealth war dead, including many lost at sea. | Free search. Status: HTTP 200. |
| RES-031 | Royal Australian Navy | <https://www.navy.gov.au/> | RAN history, ship histories, heritage and commemorations. | Free online. Status: HTTP 200. |

## Heritage law and protection

Read before any field work, map of a real site, or public release.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-032 | DCCEEW underwater cultural heritage | <https://www.dcceew.gov.au/parks-heritage/heritage/underwater-heritage> | Australian Government guidance on underwater cultural heritage and the national program. | Free online. Status: HTTP 200. |
| RES-033 | Underwater Cultural Heritage Act 2018 page | <https://www.dcceew.gov.au/parks-heritage/heritage/underwater-heritage/underwater-cultural-heritage-act> | Summary of the UCH Act and its protection of underwater heritage. | Free online. Status: HTTP 200. |

## Physics, weather and geospatial data

Use for declination, wind, current, bathymetry and chart checks. A reanalysis is a model, not an observation.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-034 | Bureau of Meteorology (BOM) | <https://www.bom.gov.au/> | Australian observations, climate data, rainfall, station records and weather maps. | Free web pages and data downloads. Automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-035 | 20th Century Reanalysis V3 (NOAA PSL) | <https://psl.noaa.gov/data/gridded/data.20thC_ReanV3.html> | Global historical reanalysis extending back to the 19th century. | Free download; registration may be requested. Status: HTTP 200. |
| RES-036 | ERA5 (Copernicus Climate Data Store) | <https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels> | Global reanalysis of the modern satellite era (from 1940). | Free with a CDS account and API token. Status: HTTP 200. |
| RES-037 | International Geomagnetic Reference Field (NOAA NCEI) | <https://www.ncei.noaa.gov/products/international-geomagnetic-reference-field> | IGRF coefficients and software for the modern field and its historical extrapolation. | Free download. Status: HTTP 200. |
| RES-038 | Geoscience Australia | <https://www.ga.gov.au/> | National geoscience data, including marine surveys and bathymetry. | Free data and portals; some products need registration. Status: HTTP 200. |
| RES-039 | AusSeabed data portal | <https://ausseabed.gov.au/data> | Marine bathymetry, backscatter, sidescan sonar and survey metadata across Australia's marine jurisdiction. | Free download. Automated fetch was blocked (HTTP 403), use a browser. Status: HTTP 403 (automated fetch blocked). |
| RES-040 | Australian Hydrographic Office | <https://www.hydro.gov.au/> | Official nautical charts, AusENC, Notices to Mariners and hydrographic publications. | Some products are paid; Notices to Mariners are public. Status: HTTP 200. |

## Indigenous data and ethics

If a case touches Aboriginal or Torres Strait Islander heritage, language, songlines, sacred sites, human remains or Indigenous data, stop and consult.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-041 | AIATSIS | <https://aiatsis.gov.au/> | Aboriginal and Torres Strait Islander research ethics guidance, collections and publications. | Free online; collections have access protocols. Status: HTTP 200. |
| RES-042 | Global Indigenous Data Alliance (CARE) | <https://www.gida-global.org/> | CARE Principles for Indigenous Data Governance (Collective benefit, Authority, Responsibility, Ethics). | Free online. Status: HTTP 200. |

## Reference aids and overseas archives

Context, vessel identity and overseas records. Treat secondary sources as leads, not proof.

| ID | Source | URL | What it holds | Access / status |
| --- | --- | --- | --- | --- |
| RES-043 | Australian Dictionary of Biography | <https://adb.anu.edu.au/> | Scholarly biographies of notable Australians. | Free online. Status: HTTP 200. |
| RES-044 | data.gov.au | <https://data.gov.au/> | Catalogue of Australian government open data. | Free; dataset licences vary. Status: HTTP 200. |
| RES-045 | The National Archives (United Kingdom) | <https://www.nationalarchives.gov.uk/> | Admiralty, Board of Trade, Colonial Office and other British records and research guides. | Free catalogue search; some records are digitised, others need a visit or copy order. Status: HTTP 200. |
| RES-046 | UK Hydrographic Office (Admiralty) | <https://www.admiralty.co.uk/> | Official hydrographic data, charts and historical information. | Some products and archive enquiries are paid. Status: HTTP 200. |
| RES-047 | Lloyd's Register Foundation | <https://www.lrfoundation.org.uk/> | Maritime safety and engineering heritage, including support for access to Lloyd's Register survey records. | Free online; archive access varies. Status: HTTP 200. |

## What this register does not do

- It does not contain archival findings. Every actual record still needs a
  row in that case's `sources.csv` with a verbatim quote, locator and rights notes.
- It does not grant access. Each institution has its own conditions.
- It does not list precise wreck positions. Those are sensitive and belong in private files.
- It does not authorise field work, diving or salvage. See `methodology/ethics-and-restrictions.md`.

## Adding a source

Add a row to both this file and `source-register.csv`. Record the URL,
region, what it holds, access notes, and the date checked. Then add the actual
record used in a case to that case's `sources.csv`.
