# Omni access key lifecycle

These commands are for a deployment administrator with filesystem access to the server's workspace database. They do not require a network admin route. The caller must protect the database and issue keys over an approved private channel; SQLite backup files remain sensitive and are not encrypted by Omni.

```sh
python app.py --db /approved/staging.sqlite3 --shared-origin https://staging.example.invalid --issue-key "Synthetic Company" "buyer" --key-ttl-days 14
python app.py --db /approved/staging.sqlite3 --revoke-key "Synthetic Company" "buyer"
```

New keys issued with `--shared-origin` expire in 30 days unless a 1–365 day lifetime is set. Reissuing a key invalidates the previous one for that account. Revoking blocks the key without deleting records, ownership, or grants. Reissuing a revoked account restores its existing grants, so review those grants before issuing again. Issuance and revocation add audit event records without the key itself.

Existing keys are not changed by upgrading, but shared mode rejects keys without an expiry. Local-only mode remains compatible. The server-console `--key-status` option reports aggregate expiry/revocation counts without identities or keys. Before opening a shared installation, rotate legacy accounts using expiring keys, withdraw outdated grants and verify expiry/revocation with synthetic users. Keep fresh keys out of shell transcripts, URLs used outside the private local launcher, and GitHub. A restore can roll back account status, including a revocation: restore offline, reconcile against the administrator's revocation record and reissue active keys before reopening access.

HTTPS, server encryption, protected delivery, rotation ownership, and recovery are still deployment gates. Setting a placeholder origin in a test does not establish those controls.
