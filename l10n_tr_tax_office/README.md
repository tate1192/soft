# Türkiye - Tax Offices (GİB)

Loads the official Turkish tax office (*vergi dairesi*) list into Odoo and lets
you pick the tax office on contacts and companies — the value e-Invoice and
e-Dispatch submissions require.

There is no tax office data in Odoo 19 `l10n_tr`; this module carries the list
that Odoo 20 ships in `l10n_tr` (`l10n_tr.tax.office`), so a v19 database has
it today.

## Contents

| Model / field | What it is |
|---|---|
| `l10n_tr.tax.office` | Tax office: `name` (as published by GİB), `code` (official numeric code), `state_id` (province / il), `state_code` (related) |
| `res.partner.l10n_tr_tax_office_id` | Tax office on the contact form, visible when the country is TR |
| `res.company.l10n_tr_tax_office_id` | Related to `partner_id.l10n_tr_tax_office_id`, editable from the company form (TR only) |

The list menu lives at *Contacts → Configuration → Localization → Tax Offices*.

## Data

`data/l10n_tr.tax.office.csv` holds 1046 tax offices from the GİB list
(`code`, `name`, `state_id:id`; province XML IDs are the `base.state_tr_XX`
records of the core `base` module). `code` is unique within a province
(constraint `unique (code, state_id)`); the same code repeats across provinces
and some office names repeat across provinces (e.g. *Yenipazar Malmüdürlüğü*),
so pick by name + province.

The file is regular module data, not `noupdate`: an upgrade re-applies the
shipped values through their XML IDs.

## Security

- `base.group_user`: read
- `base.group_partner_manager`: read / write / create / delete

## Tests

`tests/test_l10n_tr_tax_office.py` (8 tests, `post_install`): data is loaded,
known office values, unique code per province, partner field, company related
field, both forms carry the field, search by name and province, plain user can
read but not edit.

```
odoo-bin -c <conf> -d <db> -i l10n_tr_tax_office --test-tags /l10n_tr_tax_office --stop-after-init
```

## Notes

- Depends only on `contacts`; no accounting dependency.
- If the database is later upgraded to Odoo 20, `l10n_tr` ships the same
  records under its own XML IDs — the two sets coexist until ours is uninstalled.
