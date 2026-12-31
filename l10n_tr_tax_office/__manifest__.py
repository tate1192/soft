{
    "name": "Türkiye - Tax Offices (GİB)",
    "summary": "GIB tax office list (vergi dairesi) for partners and companies",
    "category": "Localization",
    "author": "Softteknik Bilişim",
    "website": "https://softteknik.com",
    "license": "LGPL-3",
    "sequence": 130,
    "version": "19.0.1.0.0",
    "depends": [
        "contacts",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/l10n_tr.tax.office.csv",
        "views/l10n_tr_tax_office_views.xml",
        "views/res_partner_views.xml",
        "views/res_company_views.xml",
    ],
    "application": False,
    "installable": True,
    "auto_install": False,
}
