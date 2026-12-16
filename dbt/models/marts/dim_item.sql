-- Materials and implants of the materials-management item master.
select item_code, label as item_label, category, unit_price, supplier from {{ ref('stg_db__item') }}
