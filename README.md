# interest-calculator

Public support site for Judgment Interest Calculator. GitHub Pages serves this directory, including `rates.json` (schema 1), the versioned federal weekly rates and variable state rates the iOS and Android apps may download.

A Monday GitHub Actions workflow fetches the official weekly 1-year Treasury constant-maturity rate from [FRED WGS1YR](https://fred.stlouisfed.org/series/WGS1YR) and opens a pull request to append it. It does not merge automatically.
