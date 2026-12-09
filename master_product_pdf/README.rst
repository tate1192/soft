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

The legacy ``/master_pdf/qr`` HTTP route remains as an alias; new reports use
``/master_product_pdf/qr``.

The ``sale_terms``, ``sale_proforma`` and ``sale_agreement`` modules must be
available in the active addons path before installing ``master_product_pdf``.
