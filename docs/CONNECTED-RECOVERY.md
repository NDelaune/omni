# Connected recovery and store planning

This workflow is for a separate practice workspace first. All supplied evidence is fictional. A new release does not automatically change a production workspace, configure remote credentials, start a scheduled task, encrypt a drive, or submit purchase orders.

## 1. Protect and recover the data (administrator)

Use the encrypted archive workflow in [Encrypted recovery](ENCRYPTED-RECOVERY.md). The new archive format authenticates encrypted backup contents. Keep its passphrase separate from the archive and test restoration into a new, offline destination. Restored account keys must be invalidated and deliberately reissued following the recovery checklist. Never replace a running workspace in place.

The active SQLite workspace and restored database are not encrypted by Omni itself. Put them on protected OS-encrypted storage and restrict access to the service account; secure the recovery keys separately. Report only verified storage protection. On Windows, identify the actual drive letters for the workspace and recovery destination, then run a read-only status check:

```powershell
python scripts/storage_readiness.py C:
```

Add any additional relevant drive letter as a separate argument. This checks the named volumes, not an arbitrary folder's effective permissions or the entire computer. Exit code 0 indicates the queried BitLocker volume(s) reported full encryption and protection on; exit code 2 means protection was not confirmed. An unverified result, including an access-denied result, must not be treated as safe. The check does not enable, disable, suspend or unlock BitLocker, read recovery keys, verify mounted-volume paths, or qualify non-Windows storage. A device administrator must independently verify the actual resolved workspace path, OS recovery procedures and filesystem permissions. Even encrypted disks do not protect against a compromised running account. See [Microsoft BitLocker status documentation](https://learn.microsoft.com/en-us/powershell/module/bitlocker/get-bitlockervolume).

## 2. Bring data in without extra staff work (administrator)

Follow [Approved feed integration](LIVE-DATA-INTEGRATION.md) to configure one approved local AWS Quick export, one POS-export feed, or a read-only SQLite view. Schedule the same runner on the server, not on each clerk's PC. External systems must already deliver authorized exports to the configured paths; this candidate does not sign into an AWS account or proprietary point-of-sale service. Test the expected layout and upstream data timestamp using fictional records before authorizing a real feed.

The scheduler retains source versions. It is not a live inventory mutation service. If an export is missing, stale, invalid, or incomplete, the prior valid source remains available and the failed refresh is reported. Store staff open the imported source in Omni and check it against the physical count before saving. Never infer a missing stock item is zero. SQL views are read-only upstream.

## 3. Plan replenishment (store owner / manager)

Open Store inventory and choose **Forecast and reorder** for an eligible store. Use reviewed coverage, count evidence and planning assumptions; check the explanation if Omni withholds a forecast. Treat recorded demand as historical evidence, not a guarantee of future sales. Do not convert missing or stale evidence into a guessed number. Recommendations never place orders, change stock, or send data to a vendor. See [Inventory forecast](INVENTORY-FORECAST.md) for a worked example.

## Production sign-off

- Confirm encrypted workspace and restore location, tested key custody, error-free recovery, and reissue of the right account keys.
- Qualify each actual provider's data export, permissions, freshness and completeness on fictional staging first. Verify that staff can confirm the right store and item quantities. Direct POS connections, AWS API authentication and live PostgreSQL acceptance remain separate tasks.
- Compare forecasts with held-out periods, then have a manager approve reorder assumptions. Verify store roles and the failure cases.
- Have a second store operator repeat an approved real close separately before deploying. Keep business exports and all recovery materials out of GitHub.
