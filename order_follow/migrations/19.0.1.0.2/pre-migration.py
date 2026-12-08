def migrate(cr, version):
    if not version:
        return
    cr.execute(
        "UPDATE order_follow SET order_status = 'free' WHERE order_status IS NULL"
    )
