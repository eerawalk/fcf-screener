# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |
| < 0.1 | No |

Security fixes are applied to the latest 0.1.x release. There is no
long-term support branch.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's private
vulnerability reporting:

https://github.com/eerawalk/fcf-screener/security/advisories/new

Do not open a public issue for a security problem, and do not include
credentials, tokens, or private account data in a report.

A useful report includes:

- the version or commit affected,
- a minimal reproduction (offline if possible; the test suite runs without
  network access),
- what an attacker could do with the flaw, and
- any suggested fix, if you have one.

You will get an acknowledgement once the report has been read. If the report
is confirmed, a fix and a security advisory will be published together, and
the reporter will be credited unless they ask not to be.

## Scope notes

fcf-screener reads only public data (SEC EDGAR company facts and Yahoo
Finance chart data) and has no runtime dependencies beyond the Python
standard library. It does not place orders, hold credentials, or connect to
brokerage accounts. Reports about the accuracy of third-party data itself
belong with the data provider; reports about this tool mishandling that data
(for example, writing files outside the requested output directory) are in
scope here.
