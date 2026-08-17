# Technical research log

Access date: 2026-08-16. Primary and official sources are preferred; package versions are frozen by `uv.lock` and the frontend lockfile.

| Source | Conclusion | Implementation consequence | License implication |
|---|---|---|---|
| [Official BIM4LCA files page](https://www.nordicsustainableconstruction.com/knowledge/2024/august/bim4lca-files) | Office and housing models were created in multiple phases and disciplines; files are reusable under CC BY-SA 4.0. | Fetch the three publisher archives and isolate the permit-phase timber office federation. | Source and adaptations remain CC BY-SA 4.0. |
| [Nordic project report chapter](https://pub.norden.org/us2024-439/8-bim-models-supporting-the-bim-based-building-lca.html) | The models support BIM/LCA research and are not evidence of a constructed or fully checked building. | Display source limitations and avoid construction-ready language. | Report is cited, not redistributed as project code. |
| [Nordic report appendix](https://pub.norden.org/us2024-439/appendix.html) | Provides project/file context and design contributors. | Preserve attribution and specification documents. | Attribution retained in NOTICE and provenance. |
| [CC BY-SA 4.0 legal code](https://creativecommons.org/licenses/by-sa/4.0/legalcode) | Attribution and ShareAlike apply to the BIM source and adaptations. | Keep data and code license boundaries explicit. | Legal code stored under `data/licenses/`. |
| [IfcOpenShell 0.8.5 documentation](https://docs.ifcopenshell.org/) | Python wheels parse IFC2x3/IFC4; PyPI is recommended for developers. | Pin 0.8.5 and retain a STEP-stream audit fallback. | LGPL-3.0-or-later dependency; dynamic Python use. |
| [OR-Tools official reference](https://developers.google.com/optimization/reference) | CP-SAT/min-cost-flow APIs support exact bounded topology decisions and recordable solver statistics. | Pin 9.15.6755 and use integer topology decisions, not raw-polyline mutation. | Apache-2.0 dependency. |
| [OpenSees manual](https://opensees.berkeley.edu/OpenSees/manuals/usermanual/OpenSeesCommandLanguageManual.pdf) | OpenSees is research software and the published license restricts unapproved commercial incorporation. | Do not make OpenSees a required core dependency in this distributable POC; Fidelity-2 remains unavailable unless an independently reviewed compatible installation is supplied. | Avoids silently imposing a noncommercial/research license on the core. |
| [NIST Technical Note 2294](https://nvlpubs.nist.gov/nistpubs/TechnicalNotes/NIST.TN.2294.pdf) | Distinguishes irreversible pipe/fitting pressure loss and documents Darcy-Weisbach plus fitting-loss measurement. | Use Darcy-Weisbach major loss and explicit minor-loss coefficients; keep elevation/static terms separate. | U.S. government technical source used as formula authority. |
| [Finnish national CO2data service](https://www.co2data.fi/) | SYKE provides open, neutral Finnish construction product/process climate data. | Treat it as the preferred future source for Finnish A1-A3 factors; no factor is imported until its record and reuse terms are captured. | Public/free access does not by itself prove a particular record's redistribution license. |
| [U.S. DOE EnergyPlus](https://www.energy.gov/cmei/buildings/articles/energyplus) | EnergyPlus is an open-source whole-building simulation engine with detailed physics and ongoing releases. | Keep whole-building energy behind a qualification and installation gate; only distribution energy is mandatory here. | Permissive/open-source, but not installed on the audited workstation. |

## Frozen tool versions

The resolved Python environment includes Python 3.12.10, IfcOpenShell 0.8.5, OR-Tools 9.15.6755, Pydantic 2.13.4, Pint 0.25.3, NumPy 2.5.2, SciPy 1.18.0, PyArrow 23.0.1, DuckDB 1.5.5, FastAPI 0.141.1, and pytest 8.4.2. Exact transitive versions and hashes are in `uv.lock`.

`scripts/audit_dependency_licenses.py` fail-closes on a missing direct Python dependency, missing locked Node package metadata, or a Node license outside the reviewed permissive set. IfcOpenShell remains an explicit LGPL-3.0-or-later dynamically used boundary; the script reports reviewed policy alongside wheel metadata rather than treating absent metadata as permission.

## Formula basis

The conceptual network models implement continuity, Darcy–Weisbach pressure loss, documented fitting coefficients, balanced aggregated three-phase voltage drop/I²R loss, and linear elastic beam/frame screens. Exact equations, parameter values, validity domains, and independent-check tolerances are stored with evaluator evidence and configs. No Eurocode certification or physical validation is claimed.
