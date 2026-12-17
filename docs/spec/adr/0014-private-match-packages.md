# ADR-0014 · Private match packages and a static portal

Accepted 2026-12-15. Keep the existing Python research server. Add a static build
that reads the same documents from a locally selected, indexed file. A single
file permits random access without extracting the entire pose archive or granting
directory access. Compress records separately so browsers can read bounded chunks.
The synthetic demo is built in a separate temporary database. The public site
contains only a fixed set of application assets, synthetic examples and public
research summaries. Do not copy the repository, database, optional sports assets
or user exports to Pages. Discard local file handles on reload. Cache only the
public application. No network fallback for missing analyses.
