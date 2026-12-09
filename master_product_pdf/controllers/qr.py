"""Internal QR generator.

``/report/barcode`` depends on reportlab's PNG backend (rlPyCairo/pycairo),
which is not installed in this environment and makes QR rendering fail with
HTTP 500. This controller renders the same QR with the ``qrcode`` library
(already a dependency of Odoo) and serves a plain PNG, so PDF templates can
rely on it instead.
"""

import io

import qrcode

from odoo import http
from odoo.http import request


class QrController(http.Controller):

    @http.route('/master_product_pdf/qr', type='http', auth='user', website=False)
    def qr(self, value=None, size=None, **kw):
        if not value:
            return request.not_found()
        try:
            size = min(max(int(size or 128), 32), 512)
        except ValueError:
            size = 128
        image = qrcode.make(value, box_size=max(1, size // 40), border=2)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        return request.make_response(
            buffer.getvalue(),
            headers=[
                ('Content-Type', 'image/png'),
                ('Cache-Control', 'public, max-age=28800'),
            ],
        )
