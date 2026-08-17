# Security

This prototype processes untrusted IFC/ZIP/JSON inputs locally. Report malformed archives, path traversal, denial-of-service inputs, dependency vulnerabilities, or unsafe artifact rendering privately to the repository maintainers.

The fetcher uses allow-listed official URLs, validates archive sizes and SHA-256 hashes before extraction, rejects archive path traversal, and never executes downloaded native BIM content. The API binds to loopback by default and has no authentication; do not expose it directly to an untrusted network.
