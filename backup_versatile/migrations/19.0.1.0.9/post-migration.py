import logging

from odoo.exceptions import UserError

from odoo.addons.backup_versatile.models.backup_secret import (
    encrypt_legacy_column,
    get_master_key,
)

_logger = logging.getLogger(__name__)

# (model name used in the AAD, table, columns to encrypt)
LEGACY_COLUMNS = (
    (
        "backup.provider.sftp",
        "backup_provider_sftp",
        ("password", "private_key", "private_key_passphrase"),
    ),
    ("backup.provider.cloud", "backup_provider_cloud", ("secret_access_key",)),
    ("backup.config", "backup_config", ("encrypt_key",)),
)


def migrate(cr, version):
    """Encrypt the credentials that older versions stored as plain text.

    The ``*_enc`` columns already exist here (post-migration runs after the
    schema update), so the plain-text column is copied over and then dropped:
    leaving it in place would keep the secret readable in the database and in
    every dump taken from it.

    Without a master key the upgrade stops instead of proceeding: carrying on
    would keep the plain-text columns behind (the exact hole this release
    closes) while the new fields read ``*_enc`` and show every credential as
    empty, so the only trace would be one log line.
    """
    key = get_master_key()
    if key is None:
        raise UserError(
            "backup_versatile: the provider credentials cannot be encrypted "
            "because no master key is available. Set ODOO_BACKUP_SECRET_KEY "
            "(base64 of 32 random bytes) in the environment of the Odoo "
            "service, or configure admin_passwd, then run the upgrade again. "
            "The upgrade stops here on purpose: leaving the plain-text "
            "credential columns in place would keep every secret readable in "
            "the database and in every dump of it."
        )
    converted = 0
    for model_name, table, columns in LEGACY_COLUMNS:
        for column in columns:
            converted += encrypt_legacy_column(cr, model_name, column, table, key)
    _logger.info(
        "backup_versatile: encrypted %s stored credential value(s)",
        converted,
    )
