# Encrypted recovery

Use this recovery workflow for approved, trusted Omni workspaces. The encrypted
container protects the **backup file**; Omni's live SQLite database, WAL files,
and restored SQLite output remain plaintext unless their storage volume is
encrypted. This does not encrypt an existing live workspace or change Windows
settings. Use Windows BitLocker/device encryption or an equivalent OS-protected
volume (verify it separately), a restricted directory ACL, and a separate
offline backup copy. Avoid shared/synced folders and never commit backups or
credential material.

## Backup and restore drill

From the Omni directory, with the pinned requirements installed on Python
3.11+ (Windows verified on Python 3.13), run the following commands in a private
interactive terminal. The passphrase prompt is hidden; select a strong unique
passphrase of at least 16 characters, ideally a randomly generated one stored
in a trusted password manager. Loss of this passphrase means the backup
cannot be recovered.

~~~text
python -m scripts.encrypted_backup backup "<workspace.sqlite3>" "<protected folder>/daily.omni-backup"
python -m scripts.encrypted_backup verify "<protected folder>/daily.omni-backup"
python -m scripts.encrypted_backup restore "<protected folder>/daily.omni-backup" "<protected folder>/drill.sqlite3" --offline
~~~

The verify command checks encryption authentication and the SQLite/Omni
integrity entirely in memory without producing a plaintext copy. Backup takes a
consistent snapshot, including committed WAL changes, checks integrity, and
writes only encrypted data to disk. Version 1 uses the maintained PyCA
cryptography library's AES-256-GCM, fresh random salt and nonce for each
backup, and scrypt (N=131072, r=8, p=1). The fixed version header, salt and nonce
are authenticated along with the ciphertext; wrong passwords, modification,
invalid size, and truncation are rejected. No passphrases are stored or
accepted as command-line arguments or environment variables.

The in-memory operations support databases up to 64 MiB and may require several
hundred MiB RAM; scrypt needs about 128 MiB and snapshots/ciphertext are held in
memory. A larger database fails closed. This is not memory wiping: sensitive
RAM can be paged or included in a crash dump. Keep the system page file and
dumps on protected storage. Only trusted backups should be restored.

The destination must be new, on a local volume supporting hard links. Existing
targets and SQLite sidecars are refused. A restrictive temporary file is
flushed and hard-linked for no-overwrite publication. **Backup** temporary
files contain ciphertext only. During **restore** a temporary staging file
containing plaintext is written inside the protected destination directory; a
crash could leave it there. The restored standalone SQLite file is plaintext and
must remain on the protected volume. On Windows, directory ACLs are the
operator's responsibility; chmod-style modes alone are not sufficient.

### Prevent restoring revoked access

Restore does not start Omni. It replaces every saved account token digest with
fresh random data, revokes every saved account, and adds a recovery audit
entry. This also applies to accounts from legacy backups with no key-state
table. Keep the destination offline and review restored account ownership,
source grants, store roles, and post-backup revocations against current
approved records. Records and permission assignments from the backup remain
for review: reissuing an account without reconciling them could restore old
permissions even though old bearer tokens no longer work.

When the review is complete, issue only approved fresh, expiring keys with
Omni's existing server-console key provisioning procedure. Start the restored
database on an isolated test port with serve-only to avoid automatically
issuing a local-owner key before the review. Verify reports, source versions,
row counts, audit evidence, inventory history, and role restrictions.
Keep the original database unchanged until the restore drill is approved. Do
not recover over a live database or move the protected copy to a public server
without separate deployment review.

## Scope and limits

This protects encrypted backup files against theft or modification without the
passphrase and prevents old tokens in this restoration workflow from becoming
valid again. It does not stop malware on an unlocked host, manage organizational key custody, provide secure deletion, implement
centralized key management, prevent an older valid encrypted backup from
being substituted, or certify an installation. Protect the backup passphrase,
maintain separate generations and a retention owner, record backup dates in a
separate controlled inventory, and exercise restoration using fictional data
before real data. The older plaintext copy tool is still available for
historical/local migration but does **not** provide these protections.

Reference: [SQLite deserialize limitations](https://www.sqlite.org/c3ref/deserialize.html).
