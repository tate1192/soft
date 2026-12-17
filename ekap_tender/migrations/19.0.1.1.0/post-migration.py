from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Move the contracting authority text to a partner record."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    partner_model = env["res.partner"].with_context(active_test=False)
    cr.execute(
        """
        SELECT DISTINCT contracting_authority
          FROM ekap_tender
         WHERE contracting_authority IS NOT NULL
           AND contracting_authority <> ''
        """
    )
    for (name,) in cr.fetchall():
        partner = partner_model.search([("name", "=", name)], limit=1)
        if not partner:
            partner = partner_model.create({"name": name, "is_company": True})
        cr.execute(
            "UPDATE ekap_tender SET partner_id = %s WHERE contracting_authority = %s",
            (partner.id, name),
        )
