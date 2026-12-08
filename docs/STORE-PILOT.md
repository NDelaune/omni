# Ten-minute store pilot

Use synthetic data on a separate workspace or staging host. This is a walkthrough to run with staff, not a claim that real staff have signed off. Keep the demo key, test data and logs in the approved environment.

1. Provision two staff accounts and a manager. Create two stores at the server console and use separate logins. Assign each staff member only to their store and the manager to both. See [store access](STORE-ACCESS.md).
2. As staff, use **Inventory → Import a count file**. Use the [synthetic count file](../examples/inventory/counts.csv), preview the three rows, select **Remember these columns**, and save. File two should contain the same named headers in a different order. The second preview should reuse the mapping.
3. As manager, open **Stock review**. Switch between both stores and check zero, low and overdue counts. The manager should not see a button to post counts. Remove one assignment and confirm that store leaves their review. Access to a store is not access to the original source files.
4. Under **Sources → Import several files**, import two new references and repeat one with changed contents but the same name. The changed collision should be reported without replacing the original. For database snapshots, run the [scheduled refresh dry run](SQL-REFRESH.md) on a synthetic read-only view.
5. Record the exact commit, operating system, task times, any wrong answers or confusing labels, and whether staff could complete steps without coaching. Ship changes only after the operator approves the workflow.

For deployment, prefer one controlled shared host rather than a separate copy of the SQLite file per store. Confirm TLS, file isolation, encryption at rest, backup and restore, service ownership, and real account approval before onboarding. The [shared staging runbook](SHARED-STAGING.md) lists those gates. Local and automated synthetic tests do not verify a production host.
