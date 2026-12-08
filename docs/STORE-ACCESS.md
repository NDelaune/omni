# Store staff and managers

Keep a separate Omni account for each person. In a shared workspace, an administrator provisions those accounts first. The store owner can then assign a role by the account's exact name:

- **Staff** can see and save counts for that particular store, using their own imports.
- **Manager** can review counts for each store they are assigned. They do not enter counts or manage assignments.
- **Owner** can save counts and assign or remove access.

Access is per store, not company-wide. Removing an assignment stops future reads and count submissions for that store; existing saved counts stay in the store unless their original import is removed. Store access does not grant access to source files. File names, versions and row locations are hidden whenever the reviewer cannot already see the original import.

Do not share access keys. Give store assignments to already-provisioned people in the same workspace. See [local recovery](LOCAL-RECOVERY.md) for backups; make sure these are protected because they contain saved records and assignments.

For shared installations, provision the owner and staff accounts using the [key lifecycle](KEY-LIFECYCLE.md), then add the store from the server console rather than giving every staff account permission to create stores:

```sh
python app.py --db /approved/staging.sqlite3 --create-store "Synthetic Company" "owner" "Downtown"
```

The owner opens **Inventory → Manage store access**, enters an already-provisioned account name, and chooses Staff or Manager. Staff and managers cannot create extra stores from the shared browser interface.
