# Data licenses

## Nordic BIM4LCA Timber Office

- Title: BIM4LCA BIM Files — Office Building, permit-phase timber federation
- Publisher: Nordic Innovation / Nordic Sustainable Construction
- Copyright: © 2024 Nordic Innovation
- License: [Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/)
- Official landing page: <https://www.nordicsustainableconstruction.com/knowledge/2024/august/bim4lca-files>
- Local legal code: `data/licenses/CC-BY-SA-4.0.txt`

The three upstream archives, the five selected IFC files, specifications, and material workbook remain CC BY-SA 4.0. Derived geometry, semantic sidecars, audits, and benchmark adaptations that contain or adapt that source remain under the same data license. They are isolated under `data/` and generated run bundles.

Raw archives are not committed to ordinary Git. `concordia fetch-data` reconstructs and verifies the exact snapshot from the official source.

Synthetic analytical fixtures authored by this project contain no copied BIM4LCA geometry and are Apache-2.0 unless a fixture declares a different license.
