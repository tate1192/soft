# Copyright 2019 - Today Softteknik (<https://www.softteknik.com>)
{
    'name': 'Master Product PDF',
    'summary': 'Master product quotation, agreement and proforma PDF reports',
    'category': 'Extra Tools',
    'author': 'Softteknik Bilişim',
    'website': 'https://softteknik.com',
    'license': 'AGPL-3',
    'version': '19.0.1.6.0',
    'depends': [
        'sale',
        'master_product',
        'master_product_sale',
        'sale_terms',
        'sale_proforma',
        'sale_agreement',
        'pluto_pdf_engine',
    ],
    'data': [
        'data/paper_formats.xml',

        'template/header_footer_v1.xml',
        'template/header_footer_v2.xml',
        'template/header_footer_v3.xml',

        'template/master_quotation_v1.xml',
        'template/master_quotation_v2.xml',
        'template/master_quotation_v3.xml',
        'template/master_agreement.xml',
        'template/master_proforma.xml',

        'views/res_company.xml',
        'views/pdf_menu.xml',
    ],
    'assets': {
        'web.report_assets_common': [
            'master_product_pdf/static/src/scss/helvetica.scss',
            'master_product_pdf/static/src/scss/master_v1.scss',
            'master_product_pdf/static/src/scss/master_v2.scss',
            'master_product_pdf/static/src/scss/master_v3.scss',
            'master_product_pdf/static/src/scss/report_tables.scss',
        ],
    },
    'application': True,
    'installable': True,
    'auto_install': False,
}
