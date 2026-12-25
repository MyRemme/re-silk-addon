# Security Policy

## Supported Versions

Security and integrity fixes are provided for the current minor release line:

| Version | Supported |
| :--- | :--- |
| 2.4.x | Yes |
| < 2.4 | No |

## Security Scope

RE Silk Add-on runs inside Blender's Python environment and operates exclusively on local Blender data-blocks and user-selected preset JSON files. Areas of security relevance include:

- Safe parsing and validation of user-imported JSON presets (`src/cyrene_silk_oneclick/presets_io.py`) without `eval`/`exec` or arbitrary code execution.
- Safe handling of `.blend` asset appending (`src/cyrene_silk_oneclick/assets/re_preset.blend`) and local file paths without path traversal or unintended file overwrites.
- No network telemetry, remote code loading, or external subprocess execution during normal add-on usage.

## Reporting a Vulnerability

If you discover a security issue (such as unsafe deserialization, path traversal, or unintended arbitrary execution via crafted preset files):

1. **Do not** open a public issue with exploit details.
2. Report it privately using GitHub's **Security → Advisories → Report a vulnerability** workflow at:
   https://github.com/MyRemme/re-silk-addon/security/advisories/new
3. Please include the affected add-on version, Blender version, reproduction steps, and a minimal test file if applicable.

We aim to acknowledge reports within 7 days and coordinate a fix and release advisory promptly.
