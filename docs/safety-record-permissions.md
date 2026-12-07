# Safety record ownership and reviewer access

The default permissions for **Hazard Identification**, **Personal Fatigue
Assessment** and **Safety Identification Rectification** let ordinary signed-in
users create records and access their own records. The `All` permission row is
scoped to the record creator through Frappe's `if_owner` permission setting.

The existing **System Manager**, **WHS Advisor - Internal** and **Lead HSE Advisor**
permission rows retain their reviewer access. System Manager also retains its
existing delete permission. Explicit document shares and Frappe User Permissions
continue to apply normally.

This matches the mobile Forms history, which already filters ordinary users to
records they created. Administrator and Lead HSE Advisor retain that screen's
existing broader history behavior. Changing the default record permissions does
not expand the history screen for other reviewer roles.

## Ownership and the form subject

Record ownership is the Frappe `owner` field. Frappe assigns ordinary new records
to the current user. For these three DocTypes, a server validation also compares
an existing record's owner with its stored owner and rejects reassignment. This
prevents a generic save request from claiming another person's record by
supplying a different owner. Normal owner edits and authorised reviewer edits do
not change ownership.

The Employee ID and other identity fields within Personal Fatigue Assessment are
form data, not access-control fields. This change does not introduce a rule that
the record subject must be the person submitting it, and does not change any
on-behalf submission policy. Those rules require a separate workflow decision.
Installation, patch and migration ownership behavior for new records remains
under Frappe's existing handling.

## Existing sites with customised permissions

These are the shipped defaults. Frappe uses a site's Custom DocPerm rows in place
of the default permission rows when custom permissions exist for a DocType. The
app does not reset or overwrite those site-specific grants during an upgrade.

A site administrator should review custom permissions for these three DocTypes
when upgrading. In particular, a custom unrestricted `All` row still grants the
access configured on that site. Keep required reviewer roles and intentional
shares while applying the site's chosen access policy. Do not reset permissions
globally or alter Employee/Project permissions to apply these defaults.

## Verification

`verto.safety.test_marketplace_permissions` exercises actual Frappe document and
list permissions, self-service creation and editing, reviewer access, and forged
owner values through the generic client APIs. It also verifies that form identity
values do not silently become a new authorization policy. Run it on the isolated
v16 test site, not as a permission-reset command on a customer site.

## Internal WHS Advisor

The `WHS Advisor - Internal` role has read access to the standalone DocTypes
shipped in the Safety module. Child rows follow the permissions of their
parent record. Existing reviewer grants continue to apply.
