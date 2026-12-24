# interest-calculator

Public support site for Judgment Interest Calculator. GitHub Pages serves this directory, including `rates.json` (schema 1), the versioned federal weekly rates and variable state rates the iOS and Android apps may download.

`federalWeeks` stays in `rates.json` so installed apps (iOS 1.3/1.4, Android 1.0/1.1) keep parsing the file. Federal (28 U.S.C. § 1961) in current iOS and Android builds is manual-rate only, so the Monday GitHub Actions updater is removed.

## Dated rates (`datedRates`, read by iOS 1.4 and later)

`rates.json` stays schema 1. The optional top-level `datedRates` block lets any single-rate state carry dated periods, so a new year's rate can ship without a new app version. Older apps (iOS 1.3, Android 1.0.0) ignore the block.

```json
"datedRates": {
  "northDakota": {"post": [{"start": "2027-01-01", "end": "2027-12-31", "rate": 10.00, "source": "https://..."}]},
  "newHampshire": {"pre": [...], "post": [...]},
  "nevada": {"prime": [{"start": "2027-01-01", "prime": 7.00, "source": "https://..."}]}
}
```

- Keys are the app's jurisdiction ids (for example `northDakota`, `districtOfColumbia`). `pre` is matched on today's date, `post` on the judgment entry date.
- Each row needs `start`, `rate` and an official https `source`. `end` can be left out for a rate in effect "since" its start. `label` is optional display text.
- A row overrides the app's built-in rate only for its own dates. When no row or built-in rate covers a date, the app asks the user to verify and type the rate. Nothing is carried forward.
- Texas, Tennessee, Iowa, New Jersey and Washington post-judgment rates stay in `states`. Minnesota, federal and general are not read here.
- `nevada.prime` holds the FID prime rate for each January 1 or July 1, in order, continuing the app's built-in history. The app adds 2% (or the statute's margin) itself.
- `python3 scripts/validate_rates.py rates.json` checks the block. Never add a rate without its official source.
