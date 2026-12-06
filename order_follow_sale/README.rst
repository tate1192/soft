Order Follow Sale
=================

Satış siparişlerini ve satış sipariş satırlarını ``order.follow`` kayıtlarına bağlar.

Features
--------

- ``sale.order`` formunda takip sayısını gösteren stat butonu ve ilgili takipleri açan aksiyon.
- ``order.follow`` üzerinde ``sale_id``, ``sale_line_id`` ve ``sale_id.user_id`` üzerinden türetilen ``sale_user_id``.
- Satış siparişi değiştiğinde müşteri ve satış temsilcisinin güncellenmesi; uyumsuz satırın temizlenmesi.
- ``sale.order.order_follow_ids`` One2many alanı ile tek doğru kaynak (``order.follow.sale_id``).

Dependencies
------------

- ``sale``
- ``order_follow``

Test
----

::

    odoo-bin -c <odoo.conf> -d <db> -i order_follow_sale \
      --test-enable --test-tags /order_follow_sale --stop-after-init
