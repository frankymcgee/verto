# Marketplace audit follow-up

Frappe Cloud audit `AUD-verto-00001` assessed Verto 16.3.171 after the marketplace
preparation release was merged. It reported 17 passing checks, three failed
checks, four warnings and one blocking category. GitHub CI passing does not
replace this marketplace audit or its manual security review.

This follow-up changes concrete access boundaries. It does not suppress
the scanner, remove checks, or claim that every broad pattern is a vulnerability.

## Permission and execution changes

| Area | Resulting behavior |
| --- | --- |
| Personalised SMS | Preview requires core SMS permission and SMS Center read access. Delivery requires POST and SMS Center write access. Both checks run before reading saved recipients or rendering templates. |
| SMS templates | An isolated immutable Jinja sandbox receives scalar personalisation fields only. It has no Frappe globals or template loader. Invalid templates fail before that message is sent. |
| Raven thread replies | The existing reply event is scoped to the Raven Channel document room for the thread. The payload and after-commit delivery are retained. |
| Map records | Both point and geometry queries use permission-aware `frappe.get_list` for empty and supplied filters, without truncating the permitted result set. |
| Safety forms | Three default `All` rows are scoped to the creator with `if_owner`. Named reviewer grants remain. A validation hook rejects owner reassignment on existing records. |
| Safety Cross deployment | Source patching and shared Insights builds are available through the Bench operator console. HTTP cannot queue the deployment, including for site administrators. Status remains available in Settings. |
| Document generation | Input documents and logos must be readable File records contained in the site's file directories. Generated output is a private file owned by its creator, with a unique filename. |
| Individual client signing | Bare document names do not authorise public viewing or signing. Individual emails use the existing signed weekly approval flow for one Timesheet; legacy endpoints require a token for exactly that record. |

See [safety record permissions](safety-record-permissions.md) for the distinction
between record ownership, the subject of a form, reviewer roles and site-specific
Custom DocPerm overrides. See the [Safety Cross guide](insights-safety-cross.md)
for the operator deployment path and compatibility checks.

### SMS personalisation

The supported values are `name`, `full_name`, `first_name`, `mobile_no` and
`company`. Normal Jinja filters and conditional formatting remain available,
for example `Hello {{ first_name | upper }}`. The existing greeting and company
footer remain. Database queries, imports, Python internals and Frappe helper
calls are not part of this template interface. Saved custom templates using
those helpers must be rewritten with the supported fields.

### Existing individual approval links

Previously sent individual links containing only a Timesheet name must be
reissued as secure approval links. A document name is not a signing credential.
The same token verification, submitted-state checks, signature validation,
locking, superseded-request protection and notification handling used by weekly
group approval also apply when the group contains one record. This deliberately
closes the older unauthenticated lookup/signing path.

## Findings retained for manual review

- **External processes:** the marketplace's subprocess rule deliberately flags
  calls in CI preparation, the mobile About commit count, and the optional
  Insights installer/builder. The existing commands use argument arrays rather
  than a shell. The About command remains a static, two-second-bounded Git commit
  count. Safety Cross deployment is now behind the operator console boundary.
  These calls remain visible to the audit and still need marketplace review.
- **Broad `All` permission matching:** the scanner does not distinguish an
  owner-scoped `All` row. The three safety forms retain that role for ordinary
  self-service, with owner scoping. Other reported JHA and whiteboard DocTypes
  already have document/query permission hooks; those controls remain intact.
- **Field-change placeholders:** `verto.mobile.field_change_handlers.render_template`
  performs literal string replacement over repository-defined rules. Its name
  matches a template rule, but it does not compile Jinja or execute expressions.
  It was not renamed merely to avoid the finding.
- **Incomplete scan:** the report contains a Semgrep timeout while checking
  `verto/api/planner.py`. A rerun or manual inspection is required; a timeout is
  not a clean result.
- **SQL matching:** the grouped Timesheet lock query constructs only a list of
  parameter placeholders. Its table and column names are fixed, and Timesheet
  names are passed separately as bound parameters. The match is retained for
  review rather than rewriting safe parameterisation to evade a pattern.
- **CI output paths:** `ci/plan.py` writes fixed boolean outputs to the runner's
  `GITHUB_OUTPUT` file; this is CI orchestration, not a caller-selected app path.
  The document-generation entry point, by contrast, previously accepted caller
  paths and is now constrained to readable site File records.
- **Transaction checkpoints:** the JHA mail/review commits persist background
  delivery state. Grouped approval/rejection commits preserve the decision before
  notification. Raven commits after creating its channel/member/message state,
  and the health action commits an authorised site-scheduler change while
  respecting infrastructure pause/disable settings. These intentional boundaries
  remain visible rather than being removed to silence the rule.
- **Overrides:** existing whitelisted-method overrides still need compatibility
  review against the selected Frappe release; the audit warning is not suppressed.

The documentation link in the report returned HTTP 200 for both an anonymous
HEAD and a full GET and is retained. The listing text now says a compatible
Insights "app" to avoid the description check's broad match on "installation".
Neither adjustment is a substitute for the security review.

## Verification and release sequence

Isolated regressions cover SMS permissions and the real Jinja sandbox, both map
formats and filters, Raven event scope, the Settings deployment control, and
ownership validation. The existing full Python correctness check still runs.

`ci/run-tests.sh` additionally runs these real v16 integration modules:

- `verto.api.test_marketplace_sms`
- `verto.api.test_marketplace_document_files`
- `verto.api.test_marketplace_timesheet_signing`
- `verto.test_marketplace_geo_permissions`
- `verto.safety.test_marketplace_permissions`
- `verto.insights_safety_cross.test_actions`

They exercise real roles, document and list permissions, generic/mobile saves,
and HTTP dispatch. Only external delivery, process execution and unrelated
fixtures are isolated; the access checks under test are not bypassed.

Run the complete required CI on the final PR commit. After the owner requests
and completes the merge, submit that new `version-16` release in Frappe Cloud,
inspect the fresh audit, and give the marketplace reviewers the remaining
manual-review context. Do not mark the release approved while its audit or
review is pending.

## References

- [Frappe Cloud app authoring guidance](https://docs.frappe.io/cloud/marketplace/app-authoring-guidelines)
- [Frappe Cloud publishing workflow](https://docs.frappe.io/cloud/marketplace/publishing-an-app-to-marketplace)
- [Press subprocess audit rule](https://github.com/frappe/press/blob/master/press/marketplace/doctype/marketplace_app_audit/checks/semgrep-rules/security/command_execution.yml)
- [Jinja sandbox guidance](https://jinja.palletsprojects.com/en/stable/sandbox/)
