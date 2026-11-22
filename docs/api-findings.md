# Google API findings (Milestone 0)

What Google's Geocoding and Solar APIs actually return for German buildings, tested November 2026.
Buildings are described by type and region only - no addresses, postcodes or coordinates.

## Results

| Label | Building type | Region | Imagery quality | Imagery date | Building vs. address | Roof segments | Whole roof area |
|---|---|---|---|---|---|---|---|
| public | Large public building | Berlin | HIGH | 2023-08 | 6.3 m | 52 | 8,236 m² |
| city-1 | Urban residential | Berlin | HIGH | 2023-09 | 20.0 m | 8 | 212 m² |
| city-2 | Urban residential block | Berlin | HIGH | 2023-08 | 5.4 m | 20 | 1,223 m² |
| rural-1 | Rural house | Brandenburg | MEDIUM | 2021-05 | 14.2 m | 2 | 42 m² |
| rural-2 | Rural house | North Rhine-Westphalia | MEDIUM | 2022-07 | 0.9 m | 1 | 51 m² |
| rural-3 | Rural house | Saxony | MEDIUM | **2014-09** | 2.8 m | 1 | 163 m² |

Homeowner verification of each result (is it the right building, are pitch and orientation correct?) is **pending**.

## Findings

1. **`requiredQuality` is a minimum, not a filter.** Requesting `LOW` still returns `HIGH` data where it exists. All three rural houses only have MEDIUM-quality data, so a request requiring HIGH would not return them. (Google's documentation suggests HIGH is the default when the parameter is omitted - not verified by us.) RoofSense always sends `requiredQuality=LOW`.
2. **Expanded coverage (`BASE` quality) returned 404 for every address**, including where HIGH/MEDIUM data exists. It did not help for any tested building and is not used.
3. **Imagery can be very old.** One rural house's imagery is from 2014. Roofs renovated or fitted with panels since then won't be reflected. The imagery date must be shown to the user.
4. **Rural (MEDIUM) results are coarse.** Two of three rural houses came back as a single roof segment, which is unusual for a pitched house roof. To be verified against the real houses.
5. **"Closest building" can be the wrong building.** Distances between the geocoded address and the returned building ranged from 0.9 m to 20 m. One rural result (14 m away, 42 m²) is suspiciously small for a house - **verified by the homeowner: it is a shed on the neighbour's plot**, although the house itself is only a few metres from the geocoded point. Automatic building selection cannot be trusted on its own; the homeowner must be able to pick the roof on a map.
   After selecting the correct house on the map, the result was again only partial: for an **L-shaped house**, Google returns only the 2 faces of one wing (west and east). Clicking the other wing returns the **same building**, so the whole house is one Google building - but its roof segment model is missing the second wing's faces. The homeowner has to add those faces manually.
   Clicking on ground near buildings does not return "not found": `findClosest` snaps to the nearest building, so a click in a garden can select a neighbour's roof.
6. **Urban addresses often resolve to whole apartment blocks** (e.g. 1,223 m², 20 segments) - not a single homeowner's roof.
7. **Flat roof sections still report an azimuth** (e.g. pitch 1.9° with azimuth 196°, or exactly 0). Orientation is meaningless below a few degrees of pitch; a "flat roof" rule is needed.
8. **Near-vertical "segments" exist** (pitch 75-78°) - likely walls or dormer faces, not usable roof area.
9. **`planeHeightAtCenterMeters` is height above sea level**, not building height (rural values of 140-311 m). Not used.
10. **Geocoding needs URL encoding.** Addresses with umlauts/ß must be percent-encoded; sending raw UTF-8 returned an HTML 400 page. HTTPX's `params=` handles this.
11. **Geocoding reports errors in the JSON body with HTTP 200** (`status: ZERO_RESULTS`, `REQUEST_DENIED`), while Solar uses HTTP status codes (404 = no coverage). The clients handle both styles.
12. **Satellite map tiles are unavailable for EEA billing accounts.** In November 2026 the Map Tiles API started answering satellite session requests with HTTP 403 ("satellite tiles and 3D tiles are not available for your account and region"). Google's EEA terms apply this to projects with an EEA billing address created or modified after 8 July 2025; the Maps Static API loses its satellite and hybrid map types too. Google names the Maps JavaScript API satellite map type as the alternative. The Solar API is unaffected for our purposes (only the postcode, state and region code fields are dropped, which we don't use).
13. **Places Autocomplete (New) also suggests businesses** for a typed address (e.g. a company located at that house number). `includedPrimaryTypes: ["street_address", "premise", "subpremise", "route"]` limits suggestions to buildings and streets. Partial street names return streets (`route`), and adding a house number returns buildings (`premise`). The API must be allowed on the **server** key. On the browser key it is unused and would only widen what a visible key can do; a 403 `PERMISSION_DENIED` / `ACCESS_DENIED` was the symptom. The suggestion's `placeId` geocodes to a ROOFTOP location via the Geocoding API's `place_id` parameter.

## Open questions for later milestones

- Should results with a large building-vs-address distance (e.g. > 10 m) be flagged for the homeowner to confirm?
- What pitch threshold defines a "flat" roof? Above what pitch is a segment a wall rather than a roof?
- Should we warn when imagery is older than N years?
