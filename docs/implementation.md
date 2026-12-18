# GRID / OHIO implementation plan

Approved design: Aerial Ohio map, cream editorial sections, forest green and yellow accents. Local-only website; no publishing.

Architecture: dependency-free HTML/CSS/ES modules. Read snapshots of the user's 2025 CSV outputs; client-side tariff and sensitivity formulas are tested independently. Original Python stays unchanged.

1. Copy model outputs and source Ohio geometry/aerial imagery. Preserve source units and historical scope.
2. Implement tariff floor, 11-month billed-demand ratchet, ramp rule, and additive gas/capacity sensitivity. Verify default $2,642,775, no-history $2,468,700, ramp 42.5 MW, and stressed contract deltas.
3. Build responsive map hero, tariff lab, contract comparison, monthly market comparison, Monte Carlo evidence, searchable assumptions and downloads.
4. Check money calculations, browser controls, mobile layout, loading/errors and download links. Package standalone source folder.

Constraints: keep 70 MW; distinguish historic/assumed values; Cleveland geographic marker is not a service-territory claim; tariff applies only to Ohio Power Company case; rates are retrospective, not quotes.
