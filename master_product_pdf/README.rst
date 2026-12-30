Master Product PDF
==================

Technical module name: ``master_product_pdf``.

The module provides Master v1/v2/v3 quotation reports, the sales agreement
report and the proforma invoice report.

Historical ``master_pdf`` installations were merged into
``master_product_pdf`` by a one-time ``pre_init_hook``; that hook has been
removed now that every database carrying the legacy name has been migrated. A
database still running ``master_pdf`` must be merged before this module is
installed, otherwise its XML IDs, report actions and module dependencies stay
under the old module name.

The legacy ``/master_pdf/qr`` HTTP alias has been removed; all reports use
``/master_product_pdf/qr``.

The ``sale_terms``, ``sale_proforma`` and ``sale_agreement`` modules must be
available in the active addons path before installing ``master_product_pdf``.

Development-Stage Notes
-----------------------

* **No automated tests in this module (deliberate maintainer decision).** While
  the layouts are under active development, automated tests were intentionally
  removed to avoid pinning changing layout details. Every report is verified
  manually by rendering HTML and PDF on a clean development database; tests are
  re-introduced once layouts stabilize.
* **No migration scripts yet (no production customer databases).** During
  development XML IDs may be renamed (for example ``sale_agreement_menu`` →
  ``master_agreement_menu`` and ``sale_proforma_menu`` → ``master_proforma_menu``)
  without a migration script. On a development database where a previous version
  is already installed, reinstall the module on a fresh database (or uninstall
  and reinstall) rather than upgrading in place. Migration scripts become
  required before the first customer installation.
