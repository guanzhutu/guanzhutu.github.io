"""Nightly Pantry Ledger (食帳本) refresh for the website: no Claude quota, runs on this computer.

Windows Task Scheduler runs this every night at 00:30 (task "Personal Website Pantry Sync"):
  1. download the Google Sheet (../Pantry_Ledger/update_data.py),
  2. lock the page + snapshot into pantry/data.bin with the private.html password (lock_pantry.py),
  3. commit and push pantry/ to GitHub, only when the data really changed.

The password is kept in Windows Credential Manager (service "guanzhutu-site", user "private"),
never in a file. Save it once, typed by you in a terminal:
    python tools/nightly_pantry.py --set-password
It is checked against private.html before it is saved, so a typo is refused.

Other options:
    python tools/nightly_pantry.py            run now (what the task does)
    python tools/nightly_pantry.py --no-push  refresh and lock, but do not commit or push
Log: ../Pantry_Ledger/data/nightly_pantry.log (last 200 lines kept). Put a file named PAUSE in
../Pantry_Ledger/data/ to skip the nightly run.
"""
import getpass, hashlib, io, os, re, subprocess, sys, contextlib
from datetime import datetime
from pathlib import Path

import keyring

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "Pantry_Ledger"
STATE = SRC / "data"
LOG = STATE / "nightly_pantry.log"
LAST = STATE / "last_lock.sha256"   # fingerprint of what was last pushed (local only)
SERVICE, USER = "guanzhutu-site", "private"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(SRC))


def log(msg):
    STATE.mkdir(exist_ok=True)
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    old = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
    LOG.write_text("\n".join((old + [line])[-200:]) + "\n", encoding="utf-8")
    try:
        print(line)
    except Exception:
        pass   # pythonw has no console


def git(*args):
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def set_password():
    import lock_dmv
    pw = getpass.getpass("Password (same as private.html): ")
    lock_dmv.private_salt(pw)   # exits with a message if it does not open private.html
    keyring.set_password(SERVICE, USER, pw)
    print("Saved in Windows Credential Manager. The 00:30 task can now lock the Pantry page.")


def run(push=True):
    if (STATE / "PAUSE").exists():
        log("PAUSE file found, skipped.")
        return 0
    pw = keyring.get_password(SERVICE, USER)
    if not pw:
        log("No saved password: run  python tools/nightly_pantry.py --set-password  once.")
        return 1
    import update_data, lock_pantry
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        data = update_data.update()   # downloads the Sheet -> data/data.json, data/grocery.xlsx
    body, n_img, n_items = lock_pantry.pack()
    # generatedAt changes on every download; leave it out so an unchanged Sheet means no commit
    finger = hashlib.sha256(re.sub(rb'\\?"generatedAt\\?":\d+', b"", body)).hexdigest()
    if LAST.exists() and LAST.read_text().strip() == finger and (ROOT / "pantry" / "data.bin").exists():
        log(f"No change ({n_items} items).")
        return 0
    if push:
        git("pull", "-q", "--rebase", "--autostash")
    with contextlib.redirect_stdout(quiet):
        lock_pantry.build(pw)
    if not push:
        log(f"Locked locally ({n_items} items, {n_img} pictures); not pushed (--no-push).")
        return 0
    git("add", "pantry/data.bin", "pantry/index.html")
    if not git("diff", "--cached", "--name-only").strip():
        LAST.write_text(finger)
        log("Nothing to commit.")
        return 0
    git("commit", "-q", "-m", f"Pantry Ledger nightly snapshot ({n_items} items)")
    git("push", "-q")
    LAST.write_text(finger)
    log(f"Pushed new snapshot ({n_items} items, {n_img} pictures).")
    return 0


def main():
    if "--set-password" in sys.argv:
        return set_password()
    try:
        return run(push="--no-push" not in sys.argv)
    except SystemExit as e:   # lock_pantry / update_data stop with a message
        log(f"Stopped: {e}")
        return 1
    except Exception as e:
        log(f"Error: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main() or 0)
