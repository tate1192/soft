def migrate(cr, version):
    """Remove the employee SGK parameters the labour formula never reads."""
    if not version:
        return
    cr.execute(
        """
        DELETE FROM ekap_parameter
        WHERE code IN ('EMPLOYEE_SOCIAL_SECURITY', 'EMPLOYEE_UNEMPLOYMENT')
        """
    )
