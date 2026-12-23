# Omni shared staging acceptance

**Do not release from the synthetic test alone.** Use a dedicated staging host,
fresh SQLite database and fictional exports only. Name a deployment owner,
credential administrator, backup owner and independent reviewer before anyone
receives staging access. Do not connect the real business exports or a production
database to this drill.

## Repeat the synthetic check

From the repository, with the pinned dependencies installed:

```sh
python -m unittest discover -s tests -p test_staging_acceptance.py -v
```

The suite exercises the shared-mode WSGI application with temporary storage,
two fictional tenants and an identically named reviewer in each. It covers
invitation before acceptance, allowed originals, source tables, search,
grouping, the 24-unit calculation, snapshots, Excel and JSON exports. After
withdrawal and after restoring the backup to a separate database, it verifies
that the withdrawn source no longer appears in reviewer results and that
history requiring the source is unavailable. After deletion, it also checks
that the owner's original and dependent history are gone. It verifies the
other tenant's own sources and retained audit actions and checks that two
competing refreshes from the same preview do not both replace the active
version.

The test calls WSGI directly and uses the real local parser subprocess for the
bundled synthetic imports in place of Docker. It does **not** qualify the
network, TLS proxy, worker isolation, encrypted storage, authenticated browser
flows, monitoring, retention, a representative shared workload, or any
production infrastructure. Previously opened or exported data cannot be
recalled by withdrawing application access.

## Gates for the selected staging host

| Gate | Acceptance evidence required |
| --- | --- |
| Host and transport | Record the tested commit, host, service identity and owners. Configure the HTTPS origin and reverse proxy; expose only the proxy, match the configured Host and Origin, and do not log bearer keys. Verify browser access over valid HTTPS and that the application listener is not exposed. |
| Storage and parser | Place the database, SQLite sidecars and backup staging directory on protected, encrypted storage. Restrict them to approved service and recovery identities. Build and run the documented parser image on the selected host; prove fresh synthetic imports succeed with Docker isolation and that unavailable or failed parsing leaves the previous source version available. Review the privileges required to invoke Docker before accepting that host. |
| Account lifecycle | Issue separate staging credentials for the owner, reviewer and second tenant. Deliver through approved private channels. Shared mode rejects non-expiring keys; rotate legacy accounts before serving and check aggregate expiry counts with the server-console `--key-status` option. Test key rotation with an old and a new token; rotation is not automated expiry. Specify a reviewed expiry, revocation and owner offboarding procedure before production use. Separately show that revoking a source grant withdraws access to that source without cancelling the entire user account. |
| Isolation and concurrency | Repeat grant, accept, revoke, delete, original-file download, search, group, export and snapshot checks in the real staging browser session. Confirm that tenant data is isolated, remaining grants still work and concurrent updates cannot silently overwrite the active version. Record latency and resource limits under an agreed synthetic workload. |
| Recovery, migration and retention | Use [local recovery tooling](LOCAL-RECOVERY.md) for a consistent SQLite snapshot. Set the retention period and backup expiry owner. Restore into a separate, network-isolated workspace and verify calculations, access, originals and audit history before exposing it. An old backup may precede a withdrawal or deletion: reconcile post-backup access/deletion changes and rotate staging keys before serving the restored copy. Record the restore time and exercise rollback on the target host. |
| Monitoring and sign-off | Define health checks and alerts for uptime, parser failure, storage pressure, missing backups and recovery failures. Use synthetic tests for each alert and exclude tokens and document contents from logs. Have engineering and security reviewers disposition release blockers and record their decisions. |

Record the exact commit and instance tested, timestamps, operators, fixture
versions, expected and observed results, durations, open findings, and
pass/blocked decision. Keep this record with the controlled staging workspace.
