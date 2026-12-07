# Dependency security review — 7 December 2026

This review covers the 12 supplied Dependabot alerts #139–150, representing six
advisories across four packages. It updates Verto to **16.3.192**. Work is on
`develop` with a PR targeting `version-16`. Their source trees matched before
this change; `develop` was behind only by the preceding PR's merge commit.

## Findings and changes

| Alerts | Advisory | Affected copies | Updated version |
| --- | --- | --- | --- |
| #142, #143, #144 | [minimatch quadratic compilation](https://github.com/advisories/GHSA-cf2h-pxjq-68xw) | EditorConfig in all three apps; mobile Vue language tooling: 11.0.1 | 11.0.10 |
| #148, #149, #150 | [minimatch shared matcher cache poisoning](https://github.com/advisories/GHSA-3924-r96c-gp9w) | glob in all three apps: 11.0.9 | 11.0.10 |
| #139, #140, #141 | [glob ignore-pattern expansion limit](https://github.com/advisories/GHSA-qxr8-q827-836c) | js-beautify in all three apps; mobile Workbox build: 14.0.2 | 14.0.6 |
| #146 | [cross-spawn Windows argument injection](https://github.com/advisories/GHSA-m6qr-m48x-3xhh) | Root Excalidraw → cross-env → cross-spawn: 7.0.6 | 7.1.1 |
| #145 | [DOMPurify template expressions after reparsing](https://github.com/advisories/GHSA-qm7q-q8h9-jg8q) | Investigations → Frappe UI → DOMPurify: 3.4.17 | 3.5.0 |
| #147 | [DOMPurify nested-form template bypass](https://github.com/advisories/GHSA-hrxw-jjj6-2g2j) | Same investigations runtime copy | 3.5.0 |

The quadratic minimatch issue is fixed in 11.0.7, but 11.0.10 also fixes the
newer cache advisory. Both existing minimatch 11 copies therefore move to
11.0.10. A separate scoped `**/glob/minimatch` resolution prevents glob from
retaining 11.0.9 while EditorConfig and Vue tooling move forward. Mobile's
unrelated minimatch 5 dependency is preserved.

The earlier DOMPurify advisory is fixed in 3.4.18; the later one requires 3.5.0.
Root, mobile and planner locks already used 3.5.0. Investigations now uses the
same version, and all three app manifests explicitly constrain Frappe UI's
sanitizer to 3.5.0. Mobile's direct dependency is also pinned to 3.5.0.
The Frappe UI submodule revision and its development lock are unchanged.

A fresh root audit also identified
[GHSA-w3gc-668g-rf8f](https://github.com/advisories/GHSA-w3gc-668g-rf8f), a separate
Windows command-injection advisory affecting cross-spawn before 7.1.1. The chosen
7.1.1 release covers that issue as well as the supplied #146 alert; stopping at
7.1.0 would leave this additional finding open. No repository alert number is
assumed for that extra advisory.

Fresh app audits also found two advisories outside the supplied list. They are
fixed in the same update using scoped, compatible dependency versions:

| Additional advisory | Caller | Fix |
| --- | --- | --- |
| [ws automatic-pong memory exhaustion](https://github.com/advisories/GHSA-37g9-w4hg-h9qr) | All apps: Socket.IO / Frappe UI → engine.io-client → ws 8.21.0 or 8.21.3 | 8.23.0 |
| [Terser input sourcemap source-content leak](https://github.com/advisories/GHSA-6jpm-p5cq-9q44) | Mobile: Workbox → @rollup/plugin-terser → terser 5.48.0 | 5.51.3 |

The ws override is limited to engine.io-client; already-patched test-tool copies
are preserved. Browser builds use engine.io-client's browser transport and the
browser's WebSocket implementation; the affected `ws` copy is its Node transport.
This update does not change Frappe's separate Socket.IO server dependency tree.
Terser runs during mobile service-worker generation; the regression verifies
that `includeSources: false` omits input `sourcesContent` from the emitted map.

## Practical exposure

- **minimatch and glob:** these affected copies run in build/test tooling:
  `@vue/test-utils → js-beautify → editorconfig`, Vue language tools and mobile
  Workbox precaching. No application import accepting tenant-supplied patterns
  or matcher options was found. A malicious pattern could still exhaust a
  vulnerable tooling process; the minimatch cache issue can corrupt a later
  matching decision in that process. Upgrade rather than dismiss these alerts.
- **cross-spawn:** the installed root dependency comes through Excalidraw's
  cross-env tool. No Verto application call passing tenant data to it was found.
  The advisory requires untrusted arguments passed through `cmd.exe` on Windows;
  Linux Pilot execution does not meet that platform condition. The update also
  protects Windows development tooling.
- **DOMPurify:** this is a browser runtime dependency used by Frappe UI toast and
  error rendering. Both listed bypasses require `SAFE_FOR_TEMPLATES: true` and
  subsequent compilation of reparsed sanitized HTML as a template. Neither that
  option nor that compilation path was found in Verto or the pinned Frappe UI
  source. Vue components use compiled templates; `v-html` and `innerHTML` do not
  themselves compile Vue expressions. This is a source-based exposure assessment,
  not proof that every future integration is safe.

## Verification

The existing PR/manual **Browser layout and security** CI job already executes
`tests/dependency-compatibility.test.mjs` and `tests/security-html.e2e.py`.
The new regressions are added to those suites, preserving all existing gates:

- Real EditorConfig, glob and Vue-tooling minimatch callers must preserve
  case-sensitive results after a hostile `__proto__` options object. The reported
  64 KB wildcard compilation runs in a child process with a five-second limit.
- js-beautify and Workbox glob callers must reject the excessive ignore-pattern
  expansion, while normal ignored files, braces and EditorConfig remain covered.
- The actual cross-env → cross-spawn copy must quote the advisory's Windows
  backslash/quote and trailing-directory arguments correctly. A native-platform
  spawn also checks argument preservation. This does not claim a live Windows
  `cmd.exe` integration run.
- Workbox's actual Terser caller must retain usable source mappings while
  excluding embedded original source contents when explicitly requested.
- Real Chromium loads each app's DOMPurify copy, sanitizes the nested-form and
  orphaned-tag examples with `SAFE_FOR_TEMPLATES`, and reparses the result. No
  template delimiters may reassemble. Normal formatting and event-handler removal
  remain covered, alongside the existing chat/planner/whiteboard browser checks.

Local validation passed under Node 24.22.3, Yarn Classic 1.22.22, Python 3.14.10
and Chromium 158:

| Check | Result |
| --- | --- |
| Root, mobile, planner and investigations frozen installs | Passed; lockfile hashes unchanged |
| Fresh Yarn audits for all four application trees | Zero known vulnerabilities in each tree |
| Mobile / planner / investigations UI suites | 487 / 119 / 39 passed |
| Dependency caller/security regressions | 13 passed |
| Real Chromium HTML/security regressions | 8 passed |
| Root `yarn build`, including mobile PWA precaching | All three applications passed |
| Pinned Ruff 0.17.6 repository check | Passed |
| CI configuration / marketplace / document Python checks | 10 / 55 / 3 passed |
| Desk JS / whiteboard page-state regressions | 24 / 8 passed |

Full Frappe integration/fresh-install checks run in GitHub CI; no local Bench
result is claimed. The PR records CI outcomes and any infrastructure blockers.

The connector does not support the private Dependabot alert endpoint. This review
maps the user-supplied alert IDs to the repository locks and public upstream
advisories. No alerts are dismissed. GitHub must rescan the updated default branch
(`develop`) before alert closure can be confirmed; production receives the fix
only after the `version-16` PR is merged and deployed.
