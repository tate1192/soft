EKAP Tender Tracking
====================

EKAP tender outcome tracking on top of the **EKAP Tender** engine.

This is a separate add-on: it does not duplicate the tender, bid or calculation
models. It depends on ``ekap_tender`` and only adds fields and views.

What it adds
------------

- **Our rank** in the result notice.
- **Winning bid** amount (the winner's bid, separate from the contract price).
- **Result date**.
- **Loss reason** (price, technical score, document/qualification, disqualified,
  cancelled, other).
- **Gap to winning bid**, in money and percent: positive means our best bid was
  lower than the winner's, negative means it was higher.
- **Notes for the next bid**: the lesson to carry into the next tender.

The fields are available on the tender form under the **Tracking** page, in the
tender list, and as search filters/group-by on the loss reason. Outcome fields
are tracked in the chatter, and the loss reason is also shown when the tender is
cancelled. Turkish translations ship in ``i18n/tr.po``.

Installation
------------

Install ``ekap_tender_tracking``; ``ekap_tender`` is installed
automatically.

Tests
-----

``tests/test_tracking.py`` covers the positive/negative gap, the empty case,
cancelled bids, negative value validation and the presence of the tracking
fields on the form.

License
-------

LGPL-3.

Credits
-------

Softteknik Bilişim.
