# soft

Softteknik Bilişim'in Odoo 19 eklentileri (soft modülleri).

## Dal düzeni

- `19.0` — Odoo 19 serisi; tek dal, varsayılan dal ve aktif geliştirme
- `arsiv-main-2026-12-08` — eski `main` dalının dondurulmuş hâli (yalnız geçmiş erişimi için; üzerine commit atılmaz)

`main` dalı 2026-12-08'de kaldırıldı: içeriği `19.0` ile aynıydı, ayrı tutmak yalnızca senkron PR'ı üretiyordu.

## Notlar

- Modüller bu deponun kökünde tek klasör olarak durur (`activities_pano/`, `master_sale/`, ...).
- Odoo `addons_path` bu deponun kökünü gösterecek şekilde ayarlanır.
- Lisans: LGPL-3 (modül manifestolarındaki `license` alanı geçerlidir).
