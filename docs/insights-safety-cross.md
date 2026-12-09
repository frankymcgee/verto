# Deploying the optional Insights Safety Cross

Safety Cross adds a chart type to the shared Insights frontend. Its source patch
and build affect every site using that Insights app on the Bench. Deployment is
therefore an operation for the server operator or hosting provider, performed
from the Bench console.

Verto Mobile Settings still provides **Check Safety Cross Status** and
**Safety Cross Deployment Instructions**. Existing charts and their normal
Insights permissions are unchanged. The settings screen cannot queue a source
patch or build over HTTP, including when the signed-in user is Administrator or
a System Manager. The deployment functions are deliberately not whitelisted.

## Compatibility and preparation

The patch for Insights `v3.51.0` (commit `4684507`) is version `2.0.0`.
Insights `v3.12.2` (commit `db795c4`) continues to use patch version `1.3.0`. The installer checks the actual source for a compatible
base or known earlier patch before applying changes, and refuses an incompatible
tree. Review the source status and the Bench's hosting/deployment process before
starting a build.

Run these commands from the operator's Bench environment, replacing `<site>` with
an installed site that uses Insights:

```sh
bench --site <site> execute verto.insights_safety_cross.installer.status
```

## Pilot deployment

Use **Check Safety Cross Status** to review compatibility, then run the following
commands over SSH. Replace `<bench>` with the Pilot bench name (for example,
`my-bench`) and `<site>` with an affected site. Run each command after the
previous one succeeds.

```sh
pilot -b <bench> frappe --site <site> execute verto.insights_safety_cross.installer.install
pilot -b <bench> build --force --apps insights
pilot -b <bench> frappe --site <site> clear-cache
pilot -b <bench> restart
```

The forced build uses the patched local Insights source. If the source is already
installed and the build failed, retry from the build command. The restart affects
the whole bench. Refresh Insights after it completes.

## Synchronous operator deployment

The existing operator command applies or upgrades the patch, builds Insights,
clears the selected site's cache, and restarts the Bench:

```sh
bench --site <site> execute verto.insights_safety_cross.installer.deploy
```

Because the restart affects the Bench, schedule it according to the operator's
normal maintenance process. The command stops on failure and reports the failing
step. A failed build can leave the source patch installed; resolve the reported
build error before retrying. The installer is safe to call again for the same
packaged patch.

The lower-level source installer also remains available for deployment systems
that manage the build, cache clearing and restart themselves:

```sh
bench --site <site> execute verto.insights_safety_cross.installer.install
bench build --app insights
bench --site <site> clear-cache
```

Complete any process restart required by the hosting platform through its normal
operator controls.

## Queue from an operator console

For a Bench with a long worker, the existing queue function can be called from
the operator console. It applies the patch and builds Insights in the worker,
under a global deployment lock, then clears the site's cache. It does not restart
the Bench from inside the worker.

```sh
bench --site <site> execute verto.insights_safety_cross.actions.queue_install_and_rebuild
```

The queue retains the settings-write and Administrator/System Manager checks in
its site context. These checks are additional to console access; a site role
alone does not expose this command through an HTTP endpoint. The job uses the
long queue, deduplication and a one-hour timeout.

Some managed Bench environments expose the Frappe command helper instead of a
standalone `bench` executable. An operator can invoke the same queue command
from the Bench's `sites` directory with its own virtual environment:

```sh
../env/bin/python -m frappe.utils.bench_helper frappe --site <site> execute verto.insights_safety_cross.actions.queue_install_and_rebuild
```

After a queued deployment, use **Check Safety Cross Status** to inspect its state.
Refresh open Insights tabs after the build completes. Deployment status belongs
to the site that queued the job even though the changed source and assets are
shared by the Bench.

## Updating Insights or removing the patch

The existing removal command reverses only the known packaged patch and refuses
automatic removal if the source has changed incompatibly:

```sh
bench --site <site> execute verto.insights_safety_cross.installer.remove
```

Rebuild Insights after removing the patch. If Insights is subsequently updated,
check compatibility again before reinstalling Safety Cross. Do not remove or
rewrite other local Insights changes to force the patch to apply.

## Security review boundary

The installer and builder still invoke external processes using argument lists,
fixed commands and packaged patch files. Moving deployment to the operator
console does not remove these calls or suppress marketplace audit findings.
They remain visible for the marketplace security team's manual review.

The regression suite checks that deployment methods cannot be dispatched as HTTP
RPCs, that status remains whitelisted, and that the settings button displays
operator guidance without sending a deployment request.
