# Security Policy

## Supported Versions

Security fixes are applied to `main` and the latest `v0.5.x` release line.

| Version | Supported |
| --- | --- |
| `v0.5.x` (`main`) | Yes |
| `< v0.5.0` | No (please upgrade to the latest `v0.5.x` tag) |

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately rather than opening a public GitHub issue:

- **Email:** `hello@kenforma.org` with subject `[Security] <short summary>`
- **GitHub Security Advisories:** Use **Security → Report a vulnerability** on `Kenforma-foundation/kenforma`.

Include reproduction steps, affected commit/tag, and impact. We aim to acknowledge reports within 5 business days and coordinate a fix before public disclosure.

## Security Model & Boundaries

- **`.kenforma` and `.kendraw` files are executable Python.** Running `kenforma check`, `kenforma run`, `kenforma draw`, `kenforma export`, or `kenforma analyze` executes the target file in Python. Treat untrusted `.kenforma` / `.kendraw` files with the same care as untrusted source code.
- **Headless MCP workspace jail (`kenforma mcp --workspace <dir>`):** All file reads/writes are confined to the configured `--workspace` directory (path traversal outside the workspace is refused), and `allow_itar=False` is enforced by default.
- **Export control & classification headers:** Part files declare `# Classification: UNCONTROLLED` (or a controlled level). Controlled parts are refused by default during STEP/mesh export unless explicitly authorized by the caller.
- **No silent network access:** `kenforma check`, `kenforma run`, `kenforma tour`, `kenforma export`, `kenforma analyze`, `kenforma diff`, and `kenforma render` operate offline and do not contact external servers.
