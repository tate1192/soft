import datetime
import json
import logging
import re

from odoo import api, fields, models
from odoo.exceptions import AccessDenied, UserError, ValidationError
from odoo.tools import SQL

from . import backup_secret

_logger = logging.getLogger(__name__)


class BackupConfig(models.Model):
    """
    Main backup configuration model.

    This model defines backup configurations with support for multiple
    storage providers, scheduling, and advanced features.
    """

    _name = "backup.config"
    _description = "Backup Configuration"
    _order = "name, id desc"

    # Basic configuration
    name = fields.Char(
        string="Name",
        required=True,
        help="Human-readable name for this backup configuration",
    )
    description = fields.Text(
        string="Description", help="Optional description for this backup configuration"
    )
    active = fields.Boolean(
        string="Active",
        default=True,
        help="Whether this backup configuration is active",
    )

    # Database configuration
    database_name = fields.Char(
        string="Database Name",
        required=True,
        default=lambda self: self._get_current_database(),
        help="Name of the database to backup. Non-system backup administrators "
        "can only back up the database served by this Odoo instance.",
    )
    backup_format = fields.Selection(
        [
            ("zip", "ZIP Archive (includes filestore)"),
            ("dump", "PostgreSQL Dump (SQL only)"),
        ],
        string="Backup Format",
        required=True,
        default="zip",
        help="Format of the backup file",
    )

    # Storage providers
    local_provider_ids = fields.Many2many(
        "backup.provider.local",
        "backup_config_local_provider_rel",
        "config_id",
        "provider_id",
        string="Local Storage Providers",
        help="Local filesystem storage providers",
    )
    sftp_provider_ids = fields.Many2many(
        "backup.provider.sftp",
        "backup_config_sftp_provider_rel",
        "config_id",
        "provider_id",
        string="SFTP Storage Providers",
        help="SFTP/SSH remote storage providers",
    )
    cloud_provider_ids = fields.Many2many(
        "backup.provider.cloud",
        "backup_config_cloud_provider_rel",
        "config_id",
        "provider_id",
        string="Cloud Storage Providers",
        help="Cloud storage providers (S3 / R2 / B2 / GCS / Azure / WebDAV via rclone)",
    )
    # Retention policy
    retention_policy = fields.Selection(
        [
            ("count", "Keep Last N Backups"),
            ("days", "Keep Backups for N Days"),
            ("custom", "Custom Retention Policy"),
        ],
        string="Retention Policy",
        required=True,
        default="count",
    )
    retention_count = fields.Integer(
        string="Number of Backups to Keep",
        default=7,
        help="Number of recent backups to keep (for count-based retention)",
    )
    retention_days = fields.Integer(
        string="Days to Keep Backups",
        default=30,
        help="Number of days to keep backups (for time-based retention)",
    )
    job_retention_days = fields.Integer(
        string="Job History Retention (Days)",
        default=90,
        help="Delete backup job records (and their logs) older than this many "
        "days. The retention policy above only deletes the stored backup "
        "files, so without this the job history grows forever. 0 = keep all.",
    )
    # Advanced options
    backup_name_template = fields.Char(
        string="Backup Name Template",
        default="{database}_{timestamp}.{format}",
        help="Template for backup filenames. Available variables: {database}, "
        "{timestamp} (UTC, YYYY-MM-DD_HH-MM-SS), {format}, {config}, {job} and "
        "{attempt}. Whatever the template leaves out -- {timestamp}, "
        '{job}, and a retry\'s attempt marker "_r<N>" -- is appended to '
        "the name automatically so two runs never overwrite each other.",
    )
    verify_backups = fields.Boolean(
        string="Verify Backup Integrity",
        default=True,
        help="Verify backup integrity after creation and upload",
    )

    # Notifications
    notify_success = fields.Boolean(
        string="Notify on Success",
        default=False,
        help="Send notification when backup completes successfully",
    )
    notify_failure = fields.Boolean(
        string="Notify on Failure",
        default=True,
        help="Send notification when backup fails",
    )
    notification_emails = fields.Char(
        string="Notification Emails",
        help="Comma-separated list of email addresses for notifications",
    )

    # Encryption
    encrypt_backup = fields.Boolean(
        string="Encrypt Backup",
        default=False,
        help="Encrypt the backup file with AES-256-GCM before upload. "
        "Requires the ``cryptography`` Python package: pip install cryptography",
    )
    encrypt_key_enc = fields.Text(
        groups="backup_versatile.group_backup_admin",
    )
    encrypt_key = fields.Char(
        string="Encryption Key (base64 — 32 bytes)",
        groups="backup_versatile.group_backup_admin",
        compute="_compute_encrypt_key",
        inverse="_inverse_encrypt_key",
        store=False,
        help="AES-256 key encoded as base64 (exactly 32 bytes = 44 base64 chars). "
        'Use "Generate Encryption Key" to create one. Stored encrypted with '
        "the master key (ODOO_BACKUP_SECRET_KEY, else admin_passwd).",
    )

    @api.depends("encrypt_key_enc")
    def _compute_encrypt_key(self):
        for record in self:
            token = record.encrypt_key_enc
            record.encrypt_key = (
                backup_secret.decrypt_value(
                    token,
                    backup_secret.aad(record._name, "encrypt_key"),
                )
                if token
                else False
            )

    def _inverse_encrypt_key(self):
        for record in self:
            value = record.encrypt_key or ""
            record.encrypt_key_enc = (
                backup_secret.encrypt_value(
                    value,
                    backup_secret.aad(record._name, "encrypt_key"),
                )
                if value
                else False
            )

    secret_key_source = fields.Selection(
        selection=[
            ("env", "Environment variable"),
            ("admin_passwd", "Derived from admin_passwd"),
            ("none", "No master key"),
        ],
        string="Credential master key",
        compute="_compute_secret_key_source",
        groups="backup_versatile.group_backup_admin",
        help="Where the key that encrypts the provider credentials comes from. "
        "ODOO_BACKUP_SECRET_KEY is the production setting; the "
        "admin_passwd fallback is only there so a stock installation "
        "works out of the box.",
    )

    @api.depends()
    def _compute_secret_key_source(self):
        source = backup_secret.key_source() or "none"
        for record in self:
            record.secret_key_source = source

    # Statistics and monitoring
    last_backup_date = fields.Datetime(string="Last Backup Date", readonly=True)
    last_backup_status = fields.Selection(
        [
            ("success", "Success"),
            ("warning", "Warning"),
            ("error", "Error"),
        ],
        string="Last Backup Status",
        readonly=True,
    )
    last_backup_message = fields.Text(string="Last Backup Message", readonly=True)
    total_backups_created = fields.Integer(
        string="Total Backups Created", default=0, readonly=True
    )
    backup_success_rate = fields.Float(
        string="Success Rate (%)",
        compute="_compute_success_rate",
        store=True,
        help="Success rate based on backup job history",
    )

    # Relationship to backup jobs
    backup_job_ids = fields.One2many(
        "backup.job", "config_id", string="Backup Jobs", readonly=True
    )

    @property
    def all_providers(self):
        """Get all active configured providers."""
        providers = (
            list(self.local_provider_ids)
            + list(self.sftp_provider_ids)
            + list(self.cloud_provider_ids)
        )
        return [provider for provider in providers if provider.active]

    def _get_current_database(self):
        """Get current database name."""
        return self.env.cr.dbname

    @api.depends("backup_job_ids.status")
    def _compute_success_rate(self):
        """Compute backup success rate."""
        for record in self:
            jobs = record.backup_job_ids
            if jobs:
                successful_jobs = jobs.filtered(lambda j: j.status == "success")
                record.backup_success_rate = (len(successful_jobs) / len(jobs)) * 100
            else:
                record.backup_success_rate = 0.0

    def _assert_backup_admin(self):
        """Reject side-effecting backup actions for read-only users."""
        if not self.env.user.has_group("backup_versatile.group_backup_admin"):
            raise AccessDenied(
                self.env._(
                    "Backup administrator rights are required for this operation."
                )
            )

    def create_backup(self):
        """
        Create a backup using this configuration.

        This method creates a new backup job and processes it.
        """
        self._assert_backup_admin()
        self.ensure_one()

        if not self.active:
            raise UserError("Cannot create backup: configuration is inactive")

        if not self.all_providers:
            raise UserError("Cannot create backup: no storage providers configured")

        # Validate encryption setup before creating the job
        if self.encrypt_backup:
            if not self.encrypt_key:
                raise UserError(
                    "Encryption is enabled but no encryption key is set. "
                    'Click "Generate Encryption Key" first.'
                )
            try:
                import base64

                key = base64.b64decode(self.encrypt_key)
                if len(key) != 32:
                    raise UserError("Encryption key must be exactly 32 bytes.")
            except Exception as e:
                raise UserError(f"Invalid encryption key: {e}") from e

        # Create backup job
        is_manual = self.env.context.get("manual_execution", True)
        backup_job = self.env["backup.job"].create(
            {
                "config_id": self.id,
                "database_name": self.database_name,
                "backup_format": self.backup_format,
                "status": "running",
                "start_time": fields.Datetime.now(),
                "is_manual": is_manual,  # Flag to indicate execution type
            }
        )

        try:
            # Process the backup job
            result = backup_job._process_backup()

            # Update configuration statistics
            self._update_backup_statistics(result)

            # Send notifications if needed
            if result.get("success") and self.notify_success:
                self._send_notification(backup_job, "success")
            elif not result.get("success") and self.notify_failure:
                self._send_notification(backup_job, "failure")

            # Return appropriate response based on context
            # UI calls get notifications; cron/programmatic calls get the job
            if self.env.context.get("manual_execution", True):
                # Show user notification based on result
                if result.get("success"):
                    return {
                        "type": "ir.actions.client",
                        "tag": "display_notification",
                        "params": {
                            "title": "Backup Successful",
                            "message": (
                                f"Backup '{backup_job.backup_filename}' "
                                "created successfully."
                            ),
                            "type": "success",
                            "sticky": False,
                        },
                    }
                else:
                    return {
                        "type": "ir.actions.client",
                        "tag": "display_notification",
                        "params": {
                            "title": "Backup Failed",
                            "message": result.get(
                                "message", "Unknown error occurred during backup."
                            ),
                            "type": "danger",
                            "sticky": True,
                        },
                    }
            else:
                # For programmatic execution (cron), return the backup_job
                return backup_job
        except Exception as e:
            _logger.error("Backup creation failed: %s", str(e))
            backup_job.write(
                {
                    "status": "error",
                    "end_time": fields.Datetime.now(),
                    "error_message": str(e),
                }
            )

            # Update configuration
            self.write(
                {
                    "last_backup_date": fields.Datetime.now(),
                    "last_backup_status": "error",
                    "last_backup_message": str(e),
                }
            )

            # Send failure notification
            if self.notify_failure:
                self._send_notification(backup_job, "failure")

            # Return appropriate response based on context
            if self.env.context.get("manual_execution", True):
                # Show error notification to user instead of raising
                return {
                    "type": "ir.actions.client",
                    "tag": "display_notification",
                    "params": {
                        "title": "Backup Error",
                        "message": f"Backup failed: {str(e)}",
                        "type": "danger",
                        "sticky": True,
                    },
                }
            else:
                # For programmatic execution, return the backup_job
                return backup_job

    def test_providers(self):
        """Test all configured providers."""
        self._assert_backup_admin()
        self.ensure_one()

        if not self.all_providers:
            raise UserError("No storage providers configured")

        results = []

        for provider in self.all_providers:
            try:
                result = provider.test_connection()
                results.append(
                    {
                        "provider": provider.name,
                        "success": result.get("success", False),
                        "message": result.get("message", "Unknown error"),
                    }
                )
            except Exception as e:
                results.append(
                    {"provider": provider.name, "success": False, "message": str(e)}
                )

        # Create summary message
        successful = [r for r in results if r["success"]]
        failed = [r for r in results if not r["success"]]

        if failed:
            # Some providers failed
            message_parts = []
            if successful:
                message_parts.append(f"Successful ({len(successful)}):")
                message_parts.extend(
                    [f"✓ {r['provider']}: {r['message']}" for r in successful]
                )
                message_parts.append("")  # Empty line

            message_parts.append(f"Failed ({len(failed)}):")
            message_parts.extend([f"✗ {r['provider']}: {r['message']}" for r in failed])

            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "Provider Test Results",
                    "message": "\n".join(message_parts),
                    "type": "warning",
                    "sticky": True,
                },
            }
        else:
            # All providers successful
            message_parts = [f"All provider tests successful! ({len(successful)})", ""]
            message_parts.extend(
                [f"✓ {r['provider']}: {r['message']}" for r in successful]
            )

            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "Provider Tests Successful",
                    "message": "\n".join(message_parts),
                    "type": "success",
                    "sticky": False,
                },
            }

    def action_generate_encryption_key(self):
        """Generate a random AES-256 key and store it base64-encoded."""
        self._assert_backup_admin()
        self.ensure_one()
        if self.encrypt_key:
            raise UserError(
                "An encryption key already exists. Export and store it securely "
                "before deliberately clearing this field and generating a new key."
            )
        try:
            import base64
            import secrets

            key = secrets.token_bytes(32)  # 256 bits
            encoded = base64.b64encode(key).decode()
            self.encrypt_key = encoded
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "Encryption Key Generated",
                    "message": (
                        "A new AES-256 key has been generated and saved. "
                        "IMPORTANT: Backups encrypted with this key can ONLY be "
                        "restored with the SAME key. Store this key securely! "
                        "You can copy it from the Encryption Key field."
                    ),
                    "type": "success",
                    "sticky": True,
                },
            }
        except Exception as e:
            raise UserError(f"Failed to generate encryption key: {e}") from e

    def test_retention_policy(self):
        """Test retention policy without actually deleting backups."""
        self._assert_backup_admin()
        self.ensure_one()

        results = []

        for provider in self.all_providers:
            try:
                # Get only backups whose exact filename is associated with a
                # successful upload to this provider by a successful job.
                backups = self._get_owned_backups(provider)

                # Determine which backups would be deleted
                backups_to_delete = self._get_backups_to_delete(backups)

                results.append(
                    {
                        "provider": provider.name,
                        "success": True,
                        "total_backups": len(backups),
                        "backups_to_delete": len(backups_to_delete),
                        "backups_to_keep": len(backups) - len(backups_to_delete),
                        "deletion_list": [
                            b["filename"] for b in backups_to_delete[:5]
                        ],  # Show first 5
                    }
                )

            except Exception as e:
                results.append(
                    {
                        "provider": provider.name,
                        "success": False,
                        "error": str(e),
                        "total_backups": 0,
                        "backups_to_delete": 0,
                        "backups_to_keep": 0,
                        "deletion_list": [],
                    }
                )

        # Create summary message
        message_parts = [
            f"Retention Policy Test Results ({self.retention_policy}):",
            "",
        ]

        if self.retention_policy == "count":
            message_parts.append(f"Policy: Keep last {self.retention_count} backups")
        elif self.retention_policy == "days":
            message_parts.append(f"Policy: Keep backups for {self.retention_days} days")

        message_parts.append("")

        for result in results:
            if result["success"]:
                message_parts.append(f"✓ {result['provider']}:")
                message_parts.append(f"  Total backups: {result['total_backups']}")
                message_parts.append(f"  Would delete: {result['backups_to_delete']}")
                message_parts.append(f"  Would keep: {result['backups_to_keep']}")
                if result["deletion_list"]:
                    message_parts.append(
                        f"  Files to delete: {', '.join(result['deletion_list'])}"
                    )
                    if result["backups_to_delete"] > 5:
                        message_parts.append(
                            f"    ... and {result['backups_to_delete'] - 5} more"
                        )
            else:
                message_parts.append(f"✗ {result['provider']}: {result['error']}")
            message_parts.append("")

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Retention Policy Test",
                "message": "\n".join(message_parts),
                "type": "info",
                "sticky": True,
            },
        }

    def cleanup_old_backups(self):
        """Clean up old backups according to retention policy."""
        self._assert_backup_admin()
        self.ensure_one()

        is_manual = self.env.context.get("manual_execution", True)
        results = []
        total_deleted = 0

        for provider in self.all_providers:
            try:
                # Get only backups whose exact filename is associated with a
                # successful upload to this provider by a successful job.
                backups = self._get_owned_backups(provider)

                # Determine which backups to delete
                backups_to_delete = self._get_backups_to_delete(backups)

                deleted_count = 0
                failed_count = 0

                # Delete old backups
                for backup in backups_to_delete:
                    # Local listings carry the exact path. Passing only the
                    # basename would make deletion search again and could pick
                    # a different same-named file from another subdirectory.
                    delete_target = backup["filename"]
                    if provider._name == "backup.provider.local" and backup.get(
                        "full_path"
                    ):
                        delete_target = backup["full_path"]
                    result = provider.delete_backup(delete_target)
                    if result.get("success"):
                        deleted_count += 1
                        artifact_ids = backup.get("_artifact_ids")
                        if artifact_ids:
                            self.env["backup.artifact"].browse(artifact_ids).write(
                                {
                                    "active": False,
                                    "deleted_date": fields.Datetime.now(),
                                }
                            )
                        _logger.info(
                            "Deleted old backup %s from provider %s",
                            backup["filename"],
                            provider.name,
                        )
                    else:
                        failed_count += 1
                        _logger.warning(
                            "Failed to delete backup %s from provider %s: %s",
                            backup["filename"],
                            provider.name,
                            result.get("message", "Unknown error"),
                        )

                results.append(
                    {
                        "provider": provider.name,
                        "success": True,
                        "deleted": deleted_count,
                        "failed": failed_count,
                        "total_backups": len(backups),
                    }
                )
                total_deleted += deleted_count

            except Exception as e:
                _logger.error(
                    "Error cleaning up backups for provider %s: %s",
                    provider.name,
                    str(e),
                )
                results.append(
                    {
                        "provider": provider.name,
                        "success": False,
                        "error": str(e),
                        "deleted": 0,
                        "failed": 0,
                        "total_backups": 0,
                    }
                )

        # Prune the job history too: file retention above only deletes the
        # stored backups, so the backup.job rows (and their log text) would
        # otherwise accumulate on every run.
        jobs_deleted = 0
        if self.job_retention_days:
            job_cutoff = fields.Datetime.now() - datetime.timedelta(
                days=self.job_retention_days
            )
            old_jobs = self.env["backup.job"].search(
                [
                    ("config_id", "=", self.id),
                    ("start_time", "<", job_cutoff),
                    ("status", "not in", ("running", "pending")),
                ]
            )
            if old_jobs:
                jobs_deleted = len(old_jobs)
                old_jobs.unlink()
                _logger.info(
                    "Pruned %d backup job record(s) older than %d day(s) for config %s",
                    jobs_deleted,
                    self.job_retention_days,
                    self.name,
                )

        # Close out job rows orphaned by a dead worker (see
        # backup.job._commit_progress): a killed worker leaves its job
        # committed as 'running' and nothing else ever finishes it.
        stuck_count = self.env["backup.job"]._cleanup_stuck_jobs()

        # Return notification for manual execution
        if is_manual:
            # Create summary message
            message_parts = [f"Cleanup completed! Policy: {self.retention_policy}", ""]

            if self.retention_policy == "count":
                message_parts.append(
                    f"Keeping last {self.retention_count} backups per provider"
                )
            elif self.retention_policy == "days":
                message_parts.append(f"Keeping backups for {self.retention_days} days")

            message_parts.extend(["", f"Total files deleted: {total_deleted}", ""])
            if jobs_deleted:
                message_parts.append(f"Job records pruned: {jobs_deleted}")
                message_parts.append("")
            if stuck_count:
                message_parts.append(
                    f"Interrupted jobs marked as failed: {stuck_count}"
                )
                message_parts.append("")

            for result in results:
                if result["success"]:
                    message_parts.append(f"✓ {result['provider']}:")
                    message_parts.append(f"  Total backups: {result['total_backups']}")
                    message_parts.append(f"  Deleted: {result['deleted']}")
                    if result["failed"] > 0:
                        message_parts.append(f"  Failed: {result['failed']}")
                else:
                    message_parts.append(f"✗ {result['provider']}: {result['error']}")
                message_parts.append("")

            notification_type = "success" if total_deleted > 0 else "info"
            if any(not r["success"] for r in results):
                notification_type = "warning"

            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "Backup Cleanup Results",
                    "message": "\n".join(message_parts),
                    "type": notification_type,
                    "sticky": True,
                },
            }

    @staticmethod
    def _split_provider_result_key(key):
        """Return ``(model, id)`` for a canonical provider result key."""
        if not isinstance(key, str):
            return None
        for separator in (",", ":"):
            model_name, _separator, candidate_id = key.rpartition(separator)
            if candidate_id.isdigit() and model_name.startswith("backup.provider."):
                return model_name, int(candidate_id)
        return None

    def _provider_upload_succeeded(self, job, provider):
        """Return whether a job proves a successful upload to ``provider``.

        New jobs key ``provider_results`` by provider model and database id.
        Legacy jobs used the provider name; that fallback is accepted only when
        the name is unique across every provider attached to this config and
        the result contains no canonical keys at all.
        """
        try:
            provider_results = json.loads(job.provider_results or "{}")
        except (TypeError, ValueError):
            return False
        if not isinstance(provider_results, dict):
            return False

        canonical_keys = (
            provider._provider_result_key(),
            f"{provider._name}:{provider.id}",
        )
        for key in canonical_keys:
            if key in provider_results:
                result = provider_results[key]
                return isinstance(result, dict) and result.get("success") is True

        # A canonical key is authoritative even when its result failed. Never
        # fall back to a possibly ambiguous name in that case.
        if any(self._split_provider_result_key(key) for key in provider_results):
            return False

        provider_name = provider.name
        if not provider_name:
            return False
        configured_providers = (
            list(self.local_provider_ids)
            + list(self.sftp_provider_ids)
            + list(self.cloud_provider_ids)
        )
        if sum(p.name == provider_name for p in configured_providers) != 1:
            return False
        result = provider_results.get(provider_name)
        return isinstance(result, dict) and result.get("success") is True

    def _provider_artifact_id(self, job, provider):
        """Return the durable artifact ID recorded for this provider, if any."""
        try:
            provider_results = json.loads(job.provider_results or "{}")
        except (TypeError, ValueError):
            return None
        if not isinstance(provider_results, dict):
            return None
        for key in (
            provider._provider_result_key(),
            f"{provider._name}:{provider.id}",
        ):
            result = provider_results.get(key)
            if isinstance(result, dict) and result.get("artifact_id"):
                try:
                    return int(result["artifact_id"])
                except (TypeError, ValueError):
                    return None
        return None

    def _get_owned_backups(self, provider):
        """List exact files proven to belong to this config/provider.

        Durable artifacts remain authoritative after job history is pruned.
        Legacy successful jobs are accepted only when they predate artifacts.
        Duplicate filenames without an exact object path are skipped.
        """
        listed_backups = provider.list_backups(prefix=self.database_name) or []
        backups_by_filename = {}
        for backup in listed_backups:
            filename = backup.get("filename")
            if filename:
                backups_by_filename.setdefault(filename, []).append(backup)

        owned_backups = {}
        artifacts = self.env["backup.artifact"].search(
            [
                ("config_id", "=", self.id),
                ("provider_model", "=", provider._name),
                ("provider_id", "=", provider.id),
                ("active", "=", True),
            ]
        )
        for artifact in artifacts:
            matches = backups_by_filename.get(artifact.filename, [])
            if artifact.object_path:
                matches = [
                    backup
                    for backup in matches
                    if (backup.get("full_path") or backup.get("remote_path"))
                    == artifact.object_path
                ]
            if len(matches) != 1:
                continue
            backup = dict(matches[0])
            path_key = (
                backup.get("full_path")
                or backup.get("remote_path")
                or backup["filename"]
            )
            backup["_artifact_ids"] = [artifact.id]
            owned_backups[path_key] = backup

        jobs = self.env["backup.job"].search_fetch(
            [
                ("config_id", "=", self.id),
                ("status", "=", "success"),
                ("backup_filename", "!=", False),
            ],
            ["backup_filename", "provider_results"],
        )

        for job in jobs:
            if self._provider_artifact_id(job, provider):
                continue
            if not self._provider_upload_succeeded(job, provider):
                continue
            matches = backups_by_filename.get(job.backup_filename, [])
            if len(matches) != 1:
                continue
            backup = dict(matches[0])
            path_key = (
                backup.get("full_path")
                or backup.get("remote_path")
                or backup["filename"]
            )
            owned_backups.setdefault(path_key, backup)
        return list(owned_backups.values())

    @staticmethod
    def _normalize_dt(value):
        """Normalize a datetime to naive UTC for safe comparison.

        Providers return mixed tz-aware (cloud: rclone/boto3) and naive
        (local/sftp) datetimes; comparing them raises TypeError.
        """
        if value and getattr(value, "tzinfo", None) is not None:
            return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value

    def _get_backups_to_delete(self, backups):
        """Determine which backups should be deleted based on retention policy."""
        if not backups:
            return []

        def _dt(backup):
            return (
                self._normalize_dt(
                    backup.get("created_date") or backup.get("modified_date")
                )
                or datetime.datetime.min
            )

        # Sort backups by creation date (newest first)
        sorted_backups = sorted(backups, key=_dt, reverse=True)

        backups_to_delete = []

        if self.retention_policy == "count":
            # Keep only the last N backups
            if len(sorted_backups) > self.retention_count:
                backups_to_delete = sorted_backups[self.retention_count :]
        elif self.retention_policy == "days":
            # Delete backups older than N days (naive UTC cutoff keeps the
            # comparison provider-agnostic and avoids tz-aware/naive TypeError).
            cutoff_date = datetime.datetime.now(datetime.timezone.utc).replace(
                tzinfo=None
            ) - datetime.timedelta(days=self.retention_days)

            for backup in sorted_backups:
                backup_date = _dt(backup)
                if (
                    backup_date
                    and backup_date != datetime.datetime.min
                    and backup_date < cutoff_date
                ):
                    backups_to_delete.append(backup)
        elif self.retention_policy == "custom":
            # Union of both rules: delete anything beyond the last N backups
            # OR older than N days.
            cutoff_date = datetime.datetime.now(datetime.timezone.utc).replace(
                tzinfo=None
            ) - datetime.timedelta(days=self.retention_days)
            for index, backup in enumerate(sorted_backups):
                backup_date = _dt(backup)
                beyond_count = self.retention_count and index >= self.retention_count
                too_old = (
                    backup_date
                    and backup_date != datetime.datetime.min
                    and backup_date < cutoff_date
                )
                if beyond_count or too_old:
                    backups_to_delete.append(backup)

        # Never delete the last verified copy, even when every copy is older
        # than the time-based cutoff. The caller supplies only owned backups.
        if sorted_backups:
            newest_backup = sorted_backups[0]
            backups_to_delete = [
                backup for backup in backups_to_delete if backup is not newest_backup
            ]

        return backups_to_delete

    def _update_backup_statistics(self, result):
        """Update backup statistics after a backup operation."""
        self.ensure_one()
        backup_job = result.get("backup_job")
        status = result.get("status") or getattr(backup_job, "status", None)
        if status not in ("success", "warning", "error"):
            status = "success" if result.get("success") else "error"
        message = result.get("message", "Unknown result")

        vals = {
            "last_backup_date": fields.Datetime.now(),
            "last_backup_status": status,
            "last_backup_message": message,
        }

        self.write(vals)

        if result.get("success"):
            # Increment in SQL so concurrent completed jobs cannot overwrite
            # each other by reading and writing the same cached counter. Flush
            # first so an earlier cached value cannot overwrite the increment.
            self.flush_recordset(["total_backups_created"])
            self.env.cr.execute(
                SQL(
                    "UPDATE %s SET total_backups_created = total_backups_created + 1 "
                    "WHERE id = %s",
                    SQL.identifier(self._table),
                    self.id,
                )
            )
            self.invalidate_recordset(["total_backups_created"])

    def _send_notification(self, backup_job, notification_type):
        """
        Send backup notification email.

        This method runs independently from the backup process to ensure
        email failures don't affect the backup job status.
        """
        if not self.notification_emails:
            _logger.debug("Skipping notification: no recipient emails configured")
            return

        try:
            # Check if mail server is configured
            mail_server = (
                self.env["ir.mail_server"]
                .sudo()
                .search(
                    [("active", "=", True)],
                    order="sequence asc",
                    limit=1,
                )
            )
            if not mail_server:
                _logger.warning(
                    "Cannot send backup notification: no mail server configured in Odoo"
                )
                return

            # Prepare email content
            if notification_type == "success":
                subject = f"Backup Successful: {self.name}"
                body = self._get_success_notification_body(backup_job)
            else:
                subject = f"Backup Failed: {self.name}"
                body = self._get_failure_notification_body(backup_job)

            # Get sender email
            catch_all_domain = (
                self.env["ir.config_parameter"].sudo().get_param("mail.catchall.domain")
            )
            system_email = (
                self.env["ir.config_parameter"].sudo().get_param("mail.default.from")
            )
            sender_email = (
                f"backup@{catch_all_domain}"
                if catch_all_domain
                else system_email
                if system_email
                else mail_server.smtp_user
            )

            # Validate sender email
            if not sender_email:
                _logger.warning(
                    "Cannot send backup notification: no valid sender email address"
                )
                return

            # Parse recipient emails
            recipient_emails = [
                email.strip()
                for email in self.notification_emails.split(",")
                if email.strip()
            ]
            if not recipient_emails:
                _logger.warning(
                    "Cannot send backup notification: no valid recipient emails"
                )
                return

            # Build and send email
            _logger.info(
                "Sending backup notification email from %s to %s",
                sender_email,
                recipient_emails,
            )
            msg = mail_server._build_email__(
                sender_email, recipient_emails, subject, body
            )
            mail_server.send_email(msg, mail_server_id=mail_server.id)
            _logger.info("Backup notification sent successfully")
        except Exception as e:
            # Log, do not raise: email failures must not fail the backup
            _logger.warning(
                "Failed to send backup notification for job %s (Status: %s). "
                "Error: %s. The backup result is unchanged, but the email "
                "notification failed. Please check the mail server configuration.",
                backup_job.id,
                notification_type,
                str(e),
            )

    @staticmethod
    def _format_duration(duration_seconds):
        """
        Format duration in a human-readable format.

        Args:
            duration_seconds: Duration in seconds (float)

        Returns:
            Formatted string with a matching unit, e.g. ``"45 seconds"``,
            ``"2.5 minutes"``, ``"1.2 hours"``.
        """
        if not duration_seconds:
            return "Unknown"

        # Less than 60 seconds: show as seconds (no decimals)
        if duration_seconds < 60:
            return f"{int(duration_seconds)} seconds"
        # Less than 60 minutes: show as minutes (1 decimal if needed)
        elif duration_seconds < 3600:
            minutes = duration_seconds / 60
            # Show 1 decimal only if not a whole number
            if minutes == int(minutes):
                return f"{int(minutes)} minutes"
            else:
                return f"{minutes:.1f} minutes"
        # 60 minutes or more: show as hours (1 decimal if needed)
        else:
            hours = duration_seconds / 3600
            # Show 1 decimal only if not a whole number
            if hours == int(hours):
                return f"{int(hours)} hours"
            else:
                return f"{hours:.1f} hours"

    def _get_success_notification_body(self, backup_job):
        """Generate success notification email body."""
        return """
            Backup completed successfully!
            
            Configuration: {config_name}
            Database: {database}
            Format: {format}
            Start Time: {start_time}
            End Time: {end_time}
            Duration: {duration}
            Size: {size}
            
            Backup Details:
            {details}
            
            Best regards,
            Odoo Backup System
        """.format(
            config_name=self.name,
            database=self.database_name,
            format=self.backup_format.upper(),
            start_time=backup_job.start_time.strftime("%Y-%m-%d %H:%M:%S")
            if backup_job.start_time
            else "Unknown",
            end_time=backup_job.end_time.strftime("%Y-%m-%d %H:%M:%S")
            if backup_job.end_time
            else "Unknown",
            duration=self._format_duration(backup_job.duration),
            size=backup_job.backup_size_human or "Unknown",
            details=backup_job.backup_details or "No additional details",
        )

    def _get_failure_notification_body(self, backup_job):
        """Generate failure notification email body."""
        return """
            Backup failed!
            
            Configuration: {config_name}
            Database: {database}
            Format: {format}
            Start Time: {start_time}
            Error Time: {end_time}
            
            Error Details:
            {error_message}
            
            Please check the backup configuration and try again.
            
            Best regards,
            Odoo Backup System
        """.format(
            config_name=self.name,
            database=self.database_name,
            format=self.backup_format.upper(),
            start_time=backup_job.start_time.strftime("%Y-%m-%d %H:%M:%S")
            if backup_job.start_time
            else "Unknown",
            end_time=backup_job.end_time.strftime("%Y-%m-%d %H:%M:%S")
            if backup_job.end_time
            else "Unknown",
            error_message=backup_job.error_message or "Unknown error",
        )

    # Validation methods
    @api.constrains(
        "active",
        "local_provider_ids",
        "sftp_provider_ids",
        "cloud_provider_ids",
    )
    def _check_providers(self):
        """Ensure active configurations have at least one active provider."""
        for record in self:
            # Only validate when activating a configuration (not during installation)
            if (
                record.active
                and not self.env.context.get("install_mode")
                and not self.env.context.get("module_installation")
                and not record.all_providers
            ):
                raise ValidationError(
                    self.env._(
                        "At least one active storage provider must be configured "
                        "for active backup configurations"
                    )
                )

    @api.constrains("retention_count", "retention_policy")
    def _check_retention_count(self):
        """Validate retention count."""
        for record in self:
            if (
                record.retention_policy in ("count", "custom")
                and record.retention_count < 1
            ):
                raise ValidationError("Retention count must be at least 1")

    @api.constrains("retention_days", "retention_policy")
    def _check_retention_days(self):
        """Validate retention days."""
        for record in self:
            if (
                record.retention_policy in ("days", "custom")
                and record.retention_days < 1
            ):
                raise ValidationError("Retention days must be at least 1")

    @api.constrains("job_retention_days")
    def _check_job_retention_days(self):
        """Validate job history retention days."""
        for record in self:
            if record.job_retention_days < 0:
                raise ValidationError(
                    self.env._("Job retention days must be non-negative")
                )

    @api.constrains("notification_emails")
    def _check_notification_emails(self):
        """Validate notification email format."""
        for record in self:
            if record.notification_emails:
                emails = [
                    email.strip() for email in record.notification_emails.split(",")
                ]
                email_pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"

                for email in emails:
                    if email and not re.match(email_pattern, email):
                        raise ValidationError(f"Invalid email address: {email}")

    @api.model_create_multi
    def create(self, vals_list):
        """Override create to validate configuration."""
        for vals in vals_list:
            if not vals.get("database_name"):
                vals["database_name"] = self._get_current_database()

        return super().create(vals_list)

    # Scheduled action method
    @api.model
    def run_scheduled_backups(self):
        """
        Run scheduled backups for all active configurations.

        This method is called by the scheduled action (cron job).
        """
        self._assert_backup_admin()
        # Find active backup configurations
        configs = self.search([("active", "=", True)])

        _logger.info("Running scheduled backups for %d configurations", len(configs))

        for config in configs:
            try:
                if not config.all_providers:
                    _logger.info(
                        "Skipping backup configuration %s: no active storage providers",
                        config.name,
                    )
                    continue
                _logger.info("Starting backup for configuration: %s", config.name)
                # Set context to indicate programmatic execution
                backup_job = config.with_context(manual_execution=False).create_backup()
                _logger.info(
                    "Backup completed for configuration %s, status: %s",
                    config.name,
                    backup_job.status,
                )

                # Retention is safe only after a fully successful backup. A
                # warning means at least one provider failed; an error means no
                # new verified copy may exist at all.
                if backup_job.status == "success":
                    config.with_context(manual_execution=False).cleanup_old_backups()
                else:
                    _logger.info(
                        "Skipping retention for configuration %s after "
                        "backup status: %s",
                        config.name,
                        backup_job.status,
                    )

            except Exception as e:
                _logger.error(
                    "Failed to create backup for configuration %s: %s",
                    config.name,
                    str(e),
                )
                continue
