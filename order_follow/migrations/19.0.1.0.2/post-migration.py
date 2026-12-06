def migrate(cr, version):
    if not version:
        return
    # Backfill assignees for existing records that only have a follow team.
    cr.execute(
        """
        INSERT INTO order_follow_user_rel (order_follow_id, user_id)
        SELECT follow.id, rel.res_users_id
          FROM order_follow follow
          JOIN order_follow_user_res_users_rel rel
            ON rel.order_follow_user_id = follow.follower_id
         WHERE follow.follower_id IS NOT NULL
           AND NOT EXISTS (
               SELECT 1
                 FROM order_follow_user_rel existing
                WHERE existing.order_follow_id = follow.id
           )
        ON CONFLICT DO NOTHING
        """
    )
    cr.execute("ALTER TABLE order_follow DROP COLUMN IF EXISTS kanban_state")
