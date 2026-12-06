def migrate(cr, version):
    if not version:
        return
    cr.execute("ALTER TABLE order_follow DROP COLUMN IF EXISTS kanban_state")
