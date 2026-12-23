# Operations controls review: synthetic acceptance plan

This local candidate builds on the previously reviewed six business controls. The controls do not connect directly to live POS, AWS or external supplier systems and require a selected store and approved data.

1. Product identity: establish the canonical SKU with a valid prior count. An owner/manager records an explicit exact source-system alias and evidence. The operator selects the known system at future import. Unmapped/conflicting codes block; no fuzzy automatic merges or historical rewrites.
2. Correction center: authorized managers/owners preview the effect of marking one incorrect batch void, add a reason and approve. Other valid observations remain; the voided batch is excluded from active calculations, its audit retained, and old pending previews become invalid. Reimport a genuinely corrected source as a new reviewed count.
3. Movement ledger: import a Reference file containing store ID, exact canonical SKU, movement date, unique movement ID, movement kind and whole quantity. Preview and approve facts, search by item/date/kind, reconcile an opening and closing physical count only when movement coverage and count-date boundaries are explicitly attested.

Cross-feature drill: opening physical count 4 for SKU 00007; approved supplier alias V-007; imported closing 12; receipt 10 and sale 3 produce expected 11 and variance +1. Reverse erroneous closing; reconciliation becomes unknown (not zero). Import corrected closing 11 from the alias, expected and actual now 11 and variance 0. No live exports or production records are used.

Release gates still separate: approved real close and second operator, independent store-staff acceptance, production encryption/TLS/hosting/monitoring, live database verification. macOS skipped by user request. No GitHub publication without authorization.
