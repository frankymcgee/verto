frappe.ui.form.on("Verto Internal Timesheet Approval", {
    refresh(frm) {
        const canRetry = frappe.session.user === "Administrator" || frappe.user_roles.includes("System Manager");
        if (!frm.is_new() && canRetry && !frm.doc.email_queue
                && ["Failed", "Not Configured"].includes(frm.doc.email_status)) {
            frm.add_custom_button(__("Retry Verified Timesheet Email"), () => {
                frappe.call({
                    method: "verto.api.internal_timesheet_email.retry_approval_email",
                    args: {approval_name: frm.doc.name},
                    freeze: true,
                    callback(response) {
                        if (response.message?.message) frappe.msgprint(response.message.message);
                        frm.reload_doc();
                    }
                });
            });
        }
    }
});
