import datetime
import errno
import hashlib
import logging
import os
import shutil
import tempfile

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class BackupProviderLocal(models.Model):
    """
    Local filesystem backup provider.

    Stores backups in the local filesystem with support for
    directory organization, cleanup, and verification.
    """

    _name = "backup.provider.local"
    _description = "Local Backup Provider"
    _inherit = "backup.provider.abstract"

    provider_type = fields.Selection(
        selection=[("local", "Local Storage")], default="local", readonly=True
    )

    # Local-specific configuration
    backup_directory = fields.Char(
        string="Backup Directory",
        required=True,
        default="/home/backups",
        help="Full path to the directory where backups will be stored",
    )
    create_subdirectories = fields.Boolean(
        string="Create Subdirectories",
        default=False,
        help="Create subdirectories by date for better organization",
    )
    directory_pattern = fields.Selection(
        [
            ("yyyy-mm-dd", "YYYY-MM-DD"),
            ("yyyy/mm", "YYYY/MM"),
            ("yyyy/mm/dd", "YYYY/MM/DD"),
            ("none", "No Subdirectories"),
        ],
        string="Directory Pattern",
        default="yyyy-mm-dd",
    )
    max_directory_size_gb = fields.Float(
        string="Max Directory Size (GB)",
        default=100.0,
        help="Maximum size allowed for the backup directory (0 = unlimited)",
    )
    check_disk_space = fields.Boolean(
        string="Check Disk Space",
        default=True,
        help="Check available disk space before creating backups",
    )
    min_free_space_gb = fields.Float(
        string="Minimum Free Space (GB)",
        default=5.0,
        help="Minimum free disk space required to create backups",
    )

    # Override abstract methods
    @api.private
    def test_connection(self):
        """Test local directory access and permissions."""
        self.ensure_one()

        try:
            # Check if directory exists
            if not os.path.exists(self.backup_directory):
                # Try to create it (owner-only: it will hold full DB dumps)
                os.makedirs(self.backup_directory, mode=0o700, exist_ok=True)
                message = f"Directory created successfully: {self.backup_directory}"
            else:
                message = f"Directory exists and is accessible: {self.backup_directory}"

            # Check write permissions with an unpredictable, owner-only probe.
            self._probe_directory_writable(self.backup_directory)
            message += "\nWrite permissions: OK"

            # Check disk space
            if self.check_disk_space:
                free_space = self._get_free_disk_space()
                message += "\n" + f"Available disk space: {free_space:.2f} GB"

                if free_space < self.min_free_space_gb:
                    raise UserError(
                        f"Insufficient disk space. Available: "
                        f"{free_space:.2f} GB, Required: "
                        f"{self.min_free_space_gb:.2f} GB"
                    )

            return {"success": True, "message": message}
        except Exception as e:
            error_msg = f"Connection test failed: {str(e)}"

            return {"success": False, "message": error_msg}

    @staticmethod
    def _sanitize_remote_filename(filename):
        """Return a safe basename, rejecting path traversal attempts.

        ``remote_filename`` may originate from free-text input (restore
        wizard); strip any directory components and reject ``..``/null bytes.
        """
        if not filename:
            return filename
        if "\x00" in filename:
            raise UserError("Invalid filename: null byte not allowed")
        safe = os.path.basename(filename.rstrip("/"))
        if safe in ("", ".", ".."):
            raise UserError(
                f"Invalid filename: path components are not allowed ({filename!r})"
            )
        return safe

    @api.private
    def upload_backup(self, backup_file_path, remote_filename):
        """Atomically copy backup file to local directory."""
        self.ensure_one()

        temp_path = None
        try:
            remote_filename = self._sanitize_remote_filename(remote_filename)
            # Determine target directory
            target_dir = self._get_target_directory()

            # Ensure target directory exists. Backups are full database dumps,
            # so keep both the directory and the files owner-only (0700/0600).
            os.makedirs(target_dir, mode=0o700, exist_ok=True)

            # Check available space
            if self.check_disk_space:
                backup_size = os.path.getsize(backup_file_path) / (
                    1024**3
                )  # Convert to GB
                free_space = self._get_free_disk_space()

                if free_space - backup_size < self.min_free_space_gb:
                    raise UserError(
                        "Insufficient disk space for backup. Required: "
                        f"{backup_size + self.min_free_space_gb:.2f} GB, "
                        f"Available: {free_space:.2f} GB"
                    )

            target_path = os.path.join(target_dir, remote_filename)

            # The temporary file must be in the target directory so os.replace
            # is atomic. mkstemp creates it with mode 0600 and a unique name;
            # the final filename never exposes a partially copied dump.
            # The temp name is deliberately independent of the target name:
            # NAME_MAX counts the whole component, so embedding a 255-byte
            # backup name here made the upload fail with ENAMETOOLONG after the
            # dump had already been taken.
            with open(backup_file_path, "rb") as source_file:
                file_descriptor, temp_path = tempfile.mkstemp(
                    prefix=".bv-temp-",
                    suffix=".part",
                    dir=target_dir,
                )
                try:
                    os.chmod(temp_path, 0o600)
                    with os.fdopen(file_descriptor, "wb") as target_file:
                        file_descriptor = None
                        shutil.copyfileobj(source_file, target_file, length=1024 * 1024)
                        target_file.flush()
                        os.fsync(target_file.fileno())
                finally:
                    if file_descriptor is not None:
                        os.close(file_descriptor)

                # SHA-256 comparison fails closed before the final name is
                # published. A failed verification leaves any previous final
                # backup untouched.
                if not self._verify_backup_integrity(temp_path, backup_file_path):
                    raise UserError("Backup verification failed after upload")

                os.replace(temp_path, target_path)
                temp_path = None

            # Get file stats
            file_stats = os.stat(target_path)

            return {
                "success": True,
                "message": f"Backup uploaded successfully to: {target_path}",
                "metadata": {
                    "file_path": target_path,
                    "size_bytes": file_stats.st_size,
                    "size_gb": file_stats.st_size / (1024**3),
                    "created_date": datetime.datetime.fromtimestamp(
                        file_stats.st_ctime
                    ),
                    "modified_date": datetime.datetime.fromtimestamp(
                        file_stats.st_mtime
                    ),
                },
            }
        except Exception as e:
            return {
                "success": False,
                "message": self._describe_upload_error(e),
                "metadata": {},
            }
        finally:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass
                except OSError as cleanup_error:
                    _logger.warning(
                        "Could not remove partial local backup %s: %s",
                        temp_path,
                        cleanup_error,
                    )

    @api.private
    def download_backup(self, remote_filename, local_path):
        """Copy backup file from local directory to specified path."""
        self.ensure_one()

        try:
            # Find the backup file
            backup_file_path = self._find_backup_file(remote_filename)

            if not backup_file_path or not os.path.exists(backup_file_path):
                raise UserError(f"Backup file not found: {remote_filename}")

            # Copy to target location
            shutil.copy2(backup_file_path, local_path)

            # Verify the copy
            if not self._verify_backup_integrity(local_path, backup_file_path):
                raise UserError("Backup verification failed after download")

            return {
                "success": True,
                "message": f"Backup downloaded successfully to: {local_path}",
            }
        except Exception as e:
            return {"success": False, "message": f"Download failed: {str(e)}"}

    @api.private
    def list_backups(self, prefix=None):
        """List backup files in local directory."""
        self.ensure_one()

        try:
            backups = []

            # Search in all subdirectories if using directory pattern
            search_dirs = [self.backup_directory]
            if self.create_subdirectories and self.directory_pattern != "none":
                # Add common subdirectories
                for root, dirs, _files in os.walk(self.backup_directory):
                    search_dirs.extend(
                        [
                            os.path.join(root, directory)
                            for directory in dirs
                            if not os.path.islink(os.path.join(root, directory))
                        ]
                    )

            for search_dir in search_dirs:
                if not os.path.exists(search_dir):
                    continue

                for filename in os.listdir(search_dir):
                    if prefix and not filename.startswith(prefix):
                        continue

                    file_path = os.path.join(search_dir, filename)
                    if (
                        os.path.isfile(file_path)
                        and not os.path.islink(file_path)
                        and self._is_backup_file(filename)
                    ):
                        file_stats = os.stat(file_path)

                        backups.append(
                            {
                                "filename": filename,
                                "full_path": file_path,
                                "size_bytes": file_stats.st_size,
                                "size_gb": file_stats.st_size / (1024**3),
                                "created_date": datetime.datetime.fromtimestamp(
                                    file_stats.st_ctime
                                ),
                                "modified_date": datetime.datetime.fromtimestamp(
                                    file_stats.st_mtime
                                ),
                            }
                        )

            # Sort by creation date (newest first)
            backups.sort(key=lambda x: x["created_date"], reverse=True)

            return backups
        except Exception as e:
            _logger.error("Failed to list backups: %s", str(e))
            return []

    def _resolve_full_path_for_delete(self, file_path):
        """Validate an exact listing path before deleting it."""
        if not isinstance(file_path, str) or "\x00" in file_path:
            raise UserError(self.env._("Invalid backup path"))
        if not os.path.isabs(file_path):
            raise UserError(
                self.env._("Backup deletion requires an absolute full path")
            )
        if os.path.islink(file_path):
            raise UserError(self.env._("Refusing to delete a symbolic link"))

        backup_root = os.path.realpath(self.backup_directory)
        candidate_path = os.path.realpath(file_path)
        try:
            is_inside_root = (
                os.path.commonpath(
                    [
                        backup_root,
                        candidate_path,
                    ]
                )
                == backup_root
            )
        except ValueError:
            is_inside_root = False
        if not is_inside_root:
            raise UserError(
                self.env._("Backup path is outside the configured backup directory")
            )
        if not self._is_backup_file(candidate_path):
            raise UserError(self.env._("Refusing to delete a non-backup file"))
        return candidate_path

    @api.private
    def delete_backup(self, remote_filename):
        """Delete a backup only by its exact listed full path."""
        self.ensure_one()

        try:
            # Retention passes the exact full_path returned by list_backups.
            # Never search by basename: another directory may contain a
            # different file with the same name.
            backup_file_path = self._resolve_full_path_for_delete(remote_filename)

            if not os.path.exists(backup_file_path):
                return {
                    "success": False,
                    "message": f"Backup file not found: {remote_filename}",
                }

            os.remove(backup_file_path)

            return {
                "success": True,
                "message": f"Backup file deleted successfully: {backup_file_path}",
            }
        except Exception as e:
            return {"success": False, "message": f"Delete failed: {str(e)}"}

    @api.private
    def get_storage_info(self):
        """Get local storage information."""
        self.ensure_one()

        try:
            # Get directory size
            total_size = self._get_directory_size(self.backup_directory)

            # Get disk space
            free_space = self._get_free_disk_space()
            disk_usage = shutil.disk_usage(self.backup_directory)

            return {
                "provider_type": "local",
                "backup_count": len(self.list_backups()),
                "total_backup_size_gb": total_size / (1024**3),
                "free_space_gb": free_space,
                "total_space_gb": disk_usage.total / (1024**3),
                "used_space_gb": (disk_usage.total - disk_usage.free) / (1024**3),
                "storage_path": self.backup_directory,
            }
        except Exception as e:
            _logger.error("Failed to get storage info: %s", str(e))
            return {}

    # Private utility methods

    @staticmethod
    def _probe_directory_writable(directory):
        """Probe write access without predictable names or symlink following."""
        file_descriptor, probe_path = tempfile.mkstemp(
            prefix=".backup_versatile_probe_",
            dir=directory,
        )
        try:
            with os.fdopen(file_descriptor, "w") as handle:
                file_descriptor = None
                handle.write("probe")
                handle.flush()
        finally:
            if file_descriptor is not None:
                os.close(file_descriptor)
            try:
                os.unlink(probe_path)
            except FileNotFoundError:
                pass

    def _get_target_directory(self):
        """Get the target directory for new backups."""
        if not self.create_subdirectories or self.directory_pattern == "none":
            return self.backup_directory

        now = datetime.datetime.now()

        if self.directory_pattern == "yyyy-mm-dd":
            subdir = now.strftime("%Y-%m-%d")
        elif self.directory_pattern == "yyyy/mm":
            subdir = now.strftime("%Y/%m")
        elif self.directory_pattern == "yyyy/mm/dd":
            subdir = now.strftime("%Y/%m/%d")
        else:
            subdir = ""

        return os.path.join(self.backup_directory, subdir)

    def _get_destination_path(self):
        """Return the directory new backups are written to (used in job logs)."""
        return self._get_target_directory()

    def _preflight_check(self):
        """Verify the destination directory is usable before the dump runs.

        A dump can take minutes and produce gigabytes, so finding out only
        afterwards that the target directory is not writable wastes all of it.
        The check walks up to the closest existing parent (nothing is created
        here — the upload itself creates the directory) and writes/removes a
        probe file to prove the Odoo user really can write there.
        """
        self.ensure_one()

        target_dir = self._get_target_directory()
        probe_dir = target_dir
        while probe_dir and not os.path.isdir(probe_dir):
            parent = os.path.dirname(probe_dir.rstrip("/")) or "/"
            if parent == probe_dir:
                break
            probe_dir = parent

        if not os.path.isdir(probe_dir):
            return {
                "success": False,
                "message": self._destination_problem_message(
                    target_dir,
                    "the directory does not exist and no existing parent "
                    "directory could be used to create it",
                ),
            }

        target_exists = os.path.isdir(target_dir)
        try:
            self._probe_directory_writable(probe_dir)
        except OSError as error:
            if target_exists:
                reason = (
                    "the directory exists but is not writable by the Odoo "
                    f"user ({error})"
                )
            else:
                reason = (
                    "the directory does not exist and cannot be created: "
                    f"the closest existing parent '{probe_dir}' is not writable by "
                    f"the Odoo user ({error})"
                )
            return {
                "success": False,
                "message": self._destination_problem_message(target_dir, reason),
            }

        if self.check_disk_space:
            try:
                free_space = shutil.disk_usage(probe_dir).free / (1024**3)
            except OSError:
                free_space = None
            if free_space is not None and free_space < self.min_free_space_gb:
                return {
                    "success": False,
                    "message": (
                        f"Not enough free space on the disk that holds '{target_dir}': "
                        f"{free_space:.2f} GB available, minimum configured "
                        f"is {self.min_free_space_gb:.2f} GB. "
                        "Free up space or lower 'Minimum Free Space (GB)'."
                    ),
                }

        return {
            "success": True,
            "message": f"Target directory is writable: {target_dir}",
        }

    def _destination_problem_message(self, target_dir, reason):
        """Build an actionable message for an unusable backup directory.

        A bare ``[Errno 13] Permission denied: '/home/backups'`` tells the
        operator nothing about which field to fix — and because the module
        ships ``/home/backups`` as the field default, an untouched field
        surfaces exactly like that.
        """
        return (
            f"Backup Directory '{target_dir}' cannot be used: {reason}. "
            "Set a directory the "
            "Odoo user can write to in the provider form (Storage Settings > "
            "Directory Configuration)."
        )

    def _describe_upload_error(self, error):
        """Turn an upload failure into a message that names the field to fix."""
        if isinstance(error, OSError) and error.errno in (
            errno.EACCES,
            errno.EPERM,
            errno.EROFS,
            errno.ENOENT,
            errno.ENOTDIR,
        ):
            return self._destination_problem_message(
                self._get_target_directory(), str(error)
            )
        return (
            f"Upload failed: {error} (Backup Directory: {self._get_target_directory()})"
        )

    def _find_backup_file(self, filename):
        """Find a backup file in the directory structure."""
        filename = self._sanitize_remote_filename(filename)
        # First check the root directory
        file_path = os.path.join(self.backup_directory, filename)
        if os.path.exists(file_path):
            return file_path

        # Search in subdirectories
        for root, _dirs, files in os.walk(self.backup_directory):
            if filename in files:
                return os.path.join(root, filename)

        return None

    def _is_backup_file(self, filename):
        """Check if filename is a backup file."""
        backup_extensions = [".zip", ".dump", ".sql", ".tar.gz", ".tgz"]
        return any(filename.lower().endswith(ext) for ext in backup_extensions)

    def _get_free_disk_space(self):
        """Get free disk space in GB."""
        disk_usage = shutil.disk_usage(self.backup_directory)
        return disk_usage.free / (1024**3)

    def _get_directory_size(self, directory):
        """Get total size of directory in bytes."""
        total_size = 0

        for dirpath, _dirnames, filenames in os.walk(directory):
            for filename in filenames:
                filepath = os.path.join(dirpath, filename)

                if os.path.isfile(filepath):
                    total_size += os.path.getsize(filepath)

        return total_size

    def _verify_backup_integrity(self, file1, file2):
        """Verify that two files are identical.

        Fails closed: any exception during hash computation returns False
        so a verification we could not actually perform never lets a corrupt
        or partial backup through as "verified".
        """

        def get_file_hash(filepath):
            # SHA-256 (MD5 is collision-vulnerable and unsuitable for
            # integrity verification of database backups).
            hash_sha = hashlib.sha256()
            with open(filepath, "rb") as f:
                for chunk in iter(lambda: f.read(64 * 1024), b""):
                    hash_sha.update(chunk)
            return hash_sha.hexdigest()

        try:
            return get_file_hash(file1) == get_file_hash(file2)
        except Exception as e:
            _logger.warning(
                "Backup integrity verification failed (failing closed): %s",
                e,
            )
            return False

    # Validation methods
    @api.constrains("backup_directory")
    def _check_backup_directory(self):
        """Validate backup directory path."""
        for record in self:
            if not record.backup_directory:
                raise ValidationError("Backup directory is required")

            if not os.path.isabs(record.backup_directory):
                raise ValidationError("Backup directory must be an absolute path")

    @api.constrains("min_free_space_gb")
    def _check_min_free_space(self):
        """Validate minimum free space value."""
        for record in self:
            if record.min_free_space_gb < 0:
                raise ValidationError("Minimum free space must be non-negative")
