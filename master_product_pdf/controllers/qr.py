"""Internal QR generator.

``/report/barcode`` depends on reportlab's PNG backend (rlPyCairo/pycairo),
which is not installed in this environment and makes QR rendering fail with
HTTP 500. This controller renders the same QR with the ``qrcode`` library
(already a dependency of Odoo) and serves a plain PNG, so PDF templates can
rely on it instead.
"""

import io

import qrcode
import qrcode.exceptions
from werkzeug.exceptions import BadRequest

from odoo import http
from odoo.http import request

QR_BORDER_MODULES = 4  # ISO/IEC 18004 quiet zone: at least 4 modules per side


class QrController(http.Controller):

    @http.route('/master_product_pdf/qr', type='http', auth='user', website=False)
    def qr(self, value=None, size=None, **kw):
        if not value:
            return request.not_found()
        try:
            size = min(max(int(size or 128), 32), 512)
        except (TypeError, ValueError):
            size = 128

        qr = qrcode.QRCode(border=QR_BORDER_MODULES)
        try:
            qr.add_data(value)
            qr.make(fit=True)
        except (qrcode.exceptions.DataOverflowError, ValueError):
            raise BadRequest('QR value exceeds maximum capacity') from None

        total_modules = qr.modules_count + 2 * QR_BORDER_MODULES
        qr.box_size = max(2, round(size / total_modules))

        image = qr.make_image(fill_color='black', back_color='white')
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        return request.make_response(
            buffer.getvalue(),
            headers=[
                ('Content-Type', 'image/png'),
                ('Cache-Control', 'private, max-age=28800'),
            ],
        )
