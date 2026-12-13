"""Encryption at rest for the credentials kept on backup providers.

Provider credentials (SFTP password, SSH private key and its passphrase, the
S3 secret access key, and the archive encryption key) used to sit in the
database as plain text: whoever could read the database -- or a SQL dump of
it, or a backup taken by this very module -- owned every storage target and
the key that protects the archives themselves.

They are now stored as AES-GCM ciphertext in ``*_enc`` columns and only
decrypted in memory while a provider is used. The master key lives outside
the database:

* ``ODOO_BACKUP_SECRET_KEY`` -- base64 of 32 raw bytes, the recommended source;
* otherwise it is derived (scrypt) from ``admin_passwd`` in ``odoo.conf``.

Rotating ``admin_passwd`` therefore changes the derived key: store the
credentials again (or set ``ODOO_BACKUP_SECRET_KEY`` first) before rotating it.
"""

import base64
import hashlib
import logging
import os

from odoo import fields
from odoo.exceptions import UserError
from odoo.tools import SQL, config
from odoo.tools.sql import column_exists

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:  # pragma: no cover - declared dependency, guarded anyway
    AESGCM = None

_logger = logging.getLogger(__name__)

ENV_VAR = "ODOO_BACKUP_SECRET_KEY"
TOKEN_PREFIX = "bvs1:"
NONCE_SIZE = 12
_DERIVATION_SALT = b"backup_versatile-secret-store-v1"
_ADMIN_GROUP = "backup_versatile.group_backup_admin"

_cached_key = None
_warned_plaintext = set()


def reset_cache():
    """Forget the cached master key (tests switch between key sources)."""
    global _cached_key
    _cached_key = None
    _warned_plaintext.clear()


def _derive_from_admin_password(password):
    return hashlib.scrypt(
        password.encode(),
        salt=_DERIVATION_SALT,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )


def _key_from_env():
    """Return the master key configured in the environment, or ``None``."""
    raw = os.environ.get(ENV_VAR)
    if not raw:
        return None
    try:
        key = base64.b64decode(raw.strip(), validate=True)
    except (ValueError, TypeError):
        _logger.error(
            "%s is not valid base64: stored credentials cannot be "
            "decrypted until it is fixed",
            ENV_VAR,
        )
        return None
    if len(key) != 32:
        _logger.error(
            "%s must decode to 32 bytes, got %d",
            ENV_VAR,
            len(key),
        )
        return None
    return key


def get_master_key():
    """Return the 32-byte master key, or ``None`` when none can be built.

    A defined but unusable ``ODOO_BACKUP_SECRET_KEY`` does **not** fall back to
    ``admin_passwd``: that would silently put two different keys in one
    database (credentials written before the typo become unreadable, the ones
    after it are encrypted with another key) while the operator believes the
    environment variable is in charge. The variable is the administrator's
    statement of intent -- when it is set, it is the only source.
    """
    global _cached_key
    if _cached_key is not None:
        return _cached_key
    if os.environ.get(ENV_VAR):
        _cached_key = _key_from_env()
        return _cached_key
    admin_password = config.get("admin_passwd") or ""
    if not admin_password:
        return None
    _cached_key = _derive_from_admin_password(admin_password)
    return _cached_key


def key_source():
    """Where the master key comes from: ``'env'``, ``'admin_passwd'`` or None.

    The UI turns this into a warning: the ``admin_passwd`` fallback keeps a
    stock installation working, but that password is stored in plain text in
    ``odoo.conf`` and rotating it makes every stored credential unreadable.
    """
    if os.environ.get(ENV_VAR):
        return "env" if _key_from_env() is not None else None
    if config.get("admin_passwd"):
        return "admin_passwd"
    return None


def aad(model_name, field_name):
    """Bind a ciphertext to the field it was written for."""
    return f"{model_name}.{field_name}".encode()


def encrypt_value(value, associated_data, key=None):
    """Return the ``bvs1:`` token for ``value``, or ``False`` when empty."""
    if not value:
        return False
    if AESGCM is None:
        raise UserError(
            'The "cryptography" package is required to store provider '
            "credentials encrypted."
        )
    key = key or get_master_key()
    if key is None:
        raise UserError(
            "No usable key is available to encrypt the provider credentials. "
            f"Set {ENV_VAR} (base64 of 32 random bytes) in the environment of "
            "the Odoo service; if it is already set, it is not valid base64 or "
            "does not decode to 32 bytes, and an invalid value is never "
            "replaced by the admin_passwd fallback. Check the service "
            "environment, then save the credentials again."
        )
    nonce = os.urandom(NONCE_SIZE)
    sealed = AESGCM(key).encrypt(nonce, value.encode(), associated_data)
    return TOKEN_PREFIX + base64.b64encode(nonce + sealed).decode()


def decrypt_value(token, associated_data, key=None):
    """Return the plain text for ``token``, or ``False`` when unusable."""
    if not token:
        return False
    if not token.startswith(TOKEN_PREFIX):
        # A value the migration did not reach (or one written straight into
        # the column). Keep it usable, but say so once per field.
        marker = associated_data.decode()
        if marker not in _warned_plaintext:
            _warned_plaintext.add(marker)
            _logger.warning(
                "%s holds a plain-text secret: re-save it to store it encrypted",
                marker,
            )
        return token
    key = key or get_master_key()
    if key is None or AESGCM is None:
        return False
    try:
        blob = base64.b64decode(token[len(TOKEN_PREFIX) :], validate=True)
        nonce, sealed = blob[:NONCE_SIZE], blob[NONCE_SIZE:]
        return AESGCM(key).decrypt(nonce, sealed, associated_data).decode()
    except Exception:
        _logger.warning(
            "Could not decrypt %s: the master key changed (admin_passwd "
            "rotation?) or the value was copied from another field",
            associated_data.decode(),
        )
        return False


def secret_field(name, storage_name, label, *, field_type="char", help_text=None):
    """Build a masked, non-stored field backed by an encrypted column.

    Reading decrypts ``storage_name``; writing re-encrypts it, so call sites
    keep using ``record.<name>`` exactly as before.
    """

    def compute(records):
        for record in records:
            token = record[storage_name]
            record[name] = (
                decrypt_value(token, aad(record._name, name)) if token else False
            )

    def inverse(records):
        for record in records:
            value = record[name] or ""
            record[storage_name] = (
                encrypt_value(value, aad(record._name, name)) if value else False
            )

    kwargs = {
        "compute": compute,
        "inverse": inverse,
        "store": False,
        "groups": _ADMIN_GROUP,
        "help": help_text,
    }
    if field_type == "text":
        return fields.Text(string=label, **kwargs)
    return fields.Char(string=label, **kwargs)


def secret_storage_field():
    """The column that holds the ciphertext; never shown in a view."""
    return fields.Text(groups=_ADMIN_GROUP)


def encrypt_legacy_column(cr, model_name, field_name, table, key):
    """Encrypt ``table.field_name`` into ``field_name_enc`` and drop it.

    Called from the 19.0.1.0.9 migration; also used by the tests, which is
    why it takes ``cr`` and plain identifiers instead of an environment.
    """
    if not column_exists(cr, table, field_name):
        return 0
    storage = field_name + "_enc"
    if not column_exists(cr, table, storage):
        _logger.error(
            "%s.%s exists but %s does not: recreate the column with an "
            "upgrade before encrypting it",
            table,
            field_name,
            storage,
        )
        return 0
    table_sql = SQL.identifier(table)
    column_sql = SQL.identifier(field_name)
    storage_sql = SQL.identifier(storage)
    cr.execute(
        SQL(
            "SELECT id, %s FROM %s WHERE %s IS NOT NULL AND %s != %s",
            column_sql,
            table_sql,
            column_sql,
            column_sql,
            "",
        )
    )
    rows = cr.fetchall()
    converted = 0
    for record_id, current in rows:
        if not current or current.startswith(TOKEN_PREFIX):
            continue
        cr.execute(
            SQL(
                "UPDATE %s SET %s = %s WHERE id = %s",
                table_sql,
                storage_sql,
                encrypt_value(current, aad(model_name, field_name), key=key),
                record_id,
            )
        )
        converted += 1
    cr.execute(SQL("ALTER TABLE %s DROP COLUMN %s", table_sql, column_sql))
    return converted
