#!/usr/bin/env python3
"""Upgrade drill for the credential encryption of ``backup_versatile``.

The unit tests of the module exercise the migration helper against a synthetic
table; the real path is different enough to deserve its own check -- Odoo runs
the post-migration *after* ``_auto_init`` (so the ``*_enc`` columns exist and
the plain-text one is still there), and the public fields are non-stored
compute/inverse pairs whose behaviour changes with the upgrade.

This script plays that path end to end against a throwaway database:

1. install the module from ``--old-dir``, which must be a checkout of the
   release *before* the encryption (19.0.1.0.8 or earlier -- the drill stops
   with an explanation when the plain-text columns are already gone),
2. write credentials through the ORM, so they land as plain text,
3. upgrade the same database with the code from ``--new-dir`` (this branch),
4. assert that the plain-text columns are gone, that ``*_enc`` holds ``bvs1:``
   tokens and that the ORM still returns the very same values,
5. drop the database again unless ``--keep`` is passed.

Example (local)::

    python3 backup_versatile/tools/upgrade_drill.py \
        --odoo-bin /home/tate/odoo/v19/odoo/odoo-bin \
        --conf /home/tate/odoo/v19/v19.conf \
        --old-dir /home/tate/GitHub/soft-base \
        --new-dir /home/tate/odoo/v19/apps/soft
"""

import argparse
import os
import subprocess
import sys
import tempfile
import textwrap

MODULE = "backup_versatile"
SFTP_SECRET = "DRILL-PASS"
KEY_SECRET = "DRILL-KEY-BODY"
PHRASE_SECRET = "DRILL-PHRASE"
CLOUD_SECRET = "DRILL-CLOUD-SECRET"
ARCHIVE_KEY = "DRILL-ARCHIVE-KEY"

LEGACY_COLUMNS = {
    "backup_provider_sftp": (
        "password",
        "private_key",
        "private_key_passphrase",
    ),
    "backup_provider_cloud": ("secret_access_key",),
    "backup_config": ("encrypt_key",),
}

SEED_SCRIPT = f"""\
from odoo.tools.sql import column_exists
if not column_exists(env.cr, 'backup_provider_sftp', 'password'):
    raise SystemExit(
        '--old-dir is not a pre-encryption version: the plain-text password '
        'column does not exist, so there is nothing for the migration to do'
    )
sftp = env['backup.provider.sftp'].create({{
    'name': 'drill sftp', 'hostname': 'sftp.drill.invalid', 'username': 'drill',
    'password': {SFTP_SECRET!r}, 'private_key': {KEY_SECRET!r},
    'private_key_passphrase': {PHRASE_SECRET!r},
}})
cloud = env['backup.provider.cloud'].create({{
    'name': 'drill cloud', 'bucket': 'drill-bucket',
    'secret_access_key': {CLOUD_SECRET!r},
}})
config = env['backup.config'].create({{
    'name': 'drill config', 'database_name': env.cr.dbname,
    'backup_format': 'zip', 'active': False, 'encrypt_key': {ARCHIVE_KEY!r},
}})
env.cr.commit()
cr = env.cr
cr.execute('SELECT password FROM backup_provider_sftp WHERE id = %s', (sftp.id,))
print('drill-seeded plain text:', cr.fetchone()[0])
"""

VERIFY_SCRIPT = f"""\
cr = env.cr
sftp = env['backup.provider.sftp'].search([('name', '=', 'drill sftp')], limit=1)
cloud = env['backup.provider.cloud'].search([('name', '=', 'drill cloud')], limit=1)
config = env['backup.config'].with_context(active_test=False).search(
    [('name', '=', 'drill config')], limit=1)
problems = []
if not (sftp and cloud and config):
    problems.append('seeded records disappeared during the upgrade')
if sftp.password != {SFTP_SECRET!r}:
    problems.append('sftp password did not survive the upgrade')
if sftp.private_key != {KEY_SECRET!r}:
    problems.append('sftp private key did not survive the upgrade')
if sftp.private_key_passphrase != {PHRASE_SECRET!r}:
    problems.append('sftp passphrase did not survive the upgrade')
if cloud.secret_access_key != {CLOUD_SECRET!r}:
    problems.append('cloud secret did not survive the upgrade')
if config.encrypt_key != {ARCHIVE_KEY!r}:
    problems.append('archive key did not survive the upgrade')
for table, columns in {LEGACY_COLUMNS!r}.items():
    for column in columns:
        cr.execute(
            'SELECT count(*) FROM information_schema.columns '
            'WHERE table_name = %s AND column_name = %s',
            (table, column),
        )
        if cr.fetchone()[0]:
            problems.append(f'plain-text column still exists: {{table}}.{{column}}')
for model, field in (
    (sftp, 'password_enc'),
    (sftp, 'private_key_enc'),
    (sftp, 'private_key_passphrase_enc'),
    (cloud, 'secret_access_key_enc'),
    (config, 'encrypt_key_enc'),
):
    token = model[field] or ''
    if not token.startswith('bvs1:'):
        problems.append(f'{{model._name}}.{{field}} is not a bvs1 token')
if problems:
    print('DRILL FAILED:')
    for problem in problems:
        print(' -', problem)
    raise SystemExit(1)
print('DRILL OK: plain-text columns dropped, values readable, ciphertext in place')
"""


def build_parser():
    parser = argparse.ArgumentParser(
        description="Install the base version of backup_versatile, then upgrade "
        "it with the current code and verify the credential "
        "encryption migration.",
    )
    parser.add_argument("--odoo-bin", required=True, help="path to odoo-bin")
    parser.add_argument(
        "--old-dir",
        required=True,
        help="addons directory holding a pre-encryption version "
        "(19.0.1.0.8 or earlier)",
    )
    parser.add_argument(
        "--new-dir", required=True, help="addons directory holding the version to test"
    )
    parser.add_argument("--database", default="bv_upgrade_drill")
    parser.add_argument("--conf", help="odoo.conf to read the database settings from")
    parser.add_argument("--data-dir", help="filestore directory for the drill")
    parser.add_argument(
        "--extra-arg",
        action="append",
        default=[],
        help="extra argument for every odoo-bin call (repeatable)",
    )
    parser.add_argument(
        "--keep", action="store_true", help="keep the database after a successful run"
    )
    return parser


def common_options(args, addons_dir):
    odoo_root = os.path.dirname(os.path.abspath(args.odoo_bin))
    addons_path = ",".join(
        [
            os.path.abspath(addons_dir),
            os.path.join(odoo_root, "addons"),
            os.path.join(odoo_root, "odoo", "addons"),
        ]
    )
    options = [f"--addons-path={addons_path}"]
    if args.conf:
        options += ["-c", args.conf]
    if args.data_dir:
        options += ["--data-dir", args.data_dir]
    options += ["--no-http", *args.extra_arg]
    return options


def odoo_command(args, addons_dir, *extra):
    return [
        sys.executable,
        args.odoo_bin,
        *common_options(args, addons_dir),
        *extra,
    ]


def run(command, stdin=None, label=""):
    printable = " ".join(command)
    print(f"--- {label}: {printable}")
    result = subprocess.run(
        command,
        input=stdin,
        text=True,
        capture_output=True,
    )
    if result.returncode:
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(f"{label} failed with exit code {result.returncode}")
    return result.stdout


def shell_command(args, addons_dir, database):
    return [
        sys.executable,
        args.odoo_bin,
        "shell",
        *common_options(args, addons_dir),
        "-d",
        database,
    ]


def drop_database(args):
    command = [sys.executable, args.odoo_bin, "db"]
    if args.conf:
        command += ["-c", args.conf]
    command += ["drop", args.database]
    subprocess.run(command, capture_output=True, text=True)


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not os.path.isdir(os.path.join(args.old_dir, MODULE)):
        raise SystemExit(f"{args.old_dir} does not contain {MODULE}")
    if not os.path.isdir(os.path.join(args.new_dir, MODULE)):
        raise SystemExit(f"{args.new_dir} does not contain {MODULE}")

    workdir = args.data_dir or tempfile.mkdtemp(prefix="bv_drill_")
    args.data_dir = workdir
    args.extra_arg = [*args.extra_arg, "--without-demo=all"]

    drop_database(args)
    try:
        run(
            odoo_command(
                args,
                args.old_dir,
                "-d",
                args.database,
                "-i",
                MODULE,
                "--stop-after-init",
                "--log-level=warn",
            ),
            label="install base version",
        )
        seeded = run(
            shell_command(args, args.old_dir, args.database),
            stdin=textwrap.dedent(SEED_SCRIPT),
            label="seed plain-text credentials",
        )
        print(seeded.strip().splitlines()[-1])
        run(
            odoo_command(
                args,
                args.new_dir,
                "-d",
                args.database,
                "-u",
                MODULE,
                "--stop-after-init",
                "--log-level=info",
            ),
            label="upgrade with the tested code",
        )
        verified = run(
            shell_command(args, args.new_dir, args.database),
            stdin=textwrap.dedent(VERIFY_SCRIPT),
            label="verify",
        )
        print(verified.strip().splitlines()[-1])
    finally:
        if not args.keep:
            drop_database(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
