"""Read-only Windows volume encryption readiness check for an Omni administrator."""
import argparse
import json
import os
import re
import subprocess


def classify(value, drive):
    if not isinstance(value, dict) or value.get("drive") != drive:
        return "unverified"
    if (value.get("status") == "FullyEncrypted" and value.get("protection") == "On"
            and type(value.get("percent")) is int and value["percent"] == 100):
        return "protected"
    if (value.get("status") in {"FullyEncrypted", "FullyDecrypted", "EncryptionInProgress",
                                "DecryptionInProgress", "EncryptionPaused", "DecryptionPaused"}
            and value.get("protection") in {"On", "Off"}
            and type(value.get("percent")) is int and 0 <= value["percent"] <= 100):
        return "not-confirmed-protected"
    return "unverified"


def check_drive(drive, *, os_name=os.name, runner=subprocess.run):
    drive = drive.upper()
    if not re.fullmatch(r"[A-Z]:", drive):
        raise ValueError("Specify a drive letter such as C:; do not supply a path.")
    if os_name != "nt":
        return {"drive": drive, "status": "unverified", "reason": "Windows BitLocker only"}
    # Input is a strictly validated drive letter, never a path, user script, or credential.
    command = ("$ErrorActionPreference='Stop'; "
               "$v=Get-BitLockerVolume -MountPoint '" + drive + "'; "
               "if (@($v).Count -ne 1) {throw 'Unexpected volume count'}; "
               "[pscustomobject]@{drive=[string]$v.MountPoint;"
               "status=[string]$v.VolumeStatus;protection=[string]$v.ProtectionStatus;"
               "percent=[int]$v.EncryptionPercentage}|ConvertTo-Json -Compress")
    try:
        proc = runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                      capture_output=True, text=True, timeout=15, check=True)
        data = json.loads(proc.stdout)
        result = classify(data, drive)
    except (OSError, ValueError, subprocess.SubprocessError):
        result = "unverified"
    return {"drive": drive, "status": result,
            "reason": "Check confirmed BitLocker state" if result == "protected" else
            "BitLocker protection could not be confirmed; ask an administrator to verify."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drives", nargs="+", help="Explicit drive letters for workspace and restore storage")
    args = parser.parse_args(argv)
    try:
        result = [check_drive(d) for d in dict.fromkeys(args.drives)]
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps({"scope": "selected drive letters only; no system setting changed",
                      "volumes": result}, indent=2))
    return 0 if all(x["status"] == "protected" for x in result) else 2


if __name__ == "__main__":
    raise SystemExit(main())
