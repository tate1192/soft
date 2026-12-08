{
    'name': 'Order Follow Sale',
    'summary': 'Link sale orders and sale order lines to order follow records',
    'author': 'Softteknik Bilişim',
    'website': 'https://softteknik.com',
    'license': 'AGPL-3',
    'category': 'Sales/Sales',
    'version': '19.0.1.0.1',
    'depends': [
        'sale',
        'order_follow',
    ],
    'data': [
        'views/order_follow_view.xml',
        'views/sale_order_view.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
