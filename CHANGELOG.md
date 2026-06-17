# Changelog

## 1.0.0a15

- Added richer Control Tower TUI health, incident, approval, fleet, and
  observer-detail surfaces for live dogfood review.
- Split independent observer import/join models and report unmatched causes
  separately from benign metadata-only observations.
- Kept the public distribution surface focused on product code by excluding
  legacy live runtimes and private evaluation assets from package builds.

## 1.0.0a14

- Initialized Siglum as the clean public product tree.
- Set Python distribution, import package, CLI, local home, API routes,
  headers, pairing, and secret namespace to Siglum.
- Excluded private evals, local runtime state, generated distributions, and
  archived implementation history from the public tree.
- Added a brand-boundary regression test for old product and evidence
  namespaces.
