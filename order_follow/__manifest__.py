# Copyright 2022 - Today Softteknik (<https://www.softteknik.com>)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

{
    'name': 'Order Follow',
    'summary': (
        'Track physical orders through construction, shipping, customs and service'
    ),
    'category': 'Services/Order Tracking',
    'sequence': 50,
    'author': 'Softteknik Bilişim',
    'website': 'https://softteknik.com',
    'license': 'AGPL-3',
    'version': '19.0.1.0.2',
    'depends': [
        'mail',
        'stock',
    ],
    'data': [
        'data/order_follow_data.xml',
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/order_follow_view.xml',
        'views/order_follow_user_view.xml',
        'views/order_extra_view.xml',
        'views/order_stage_tag_view.xml',
        'views/order_follow_menu.xml',
        'views/stock_product_lot.xml',
    ],
    'application': True,
    'installable': True,
    'auto_install': False,
}
