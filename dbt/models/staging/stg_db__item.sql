select item_code, label, category, unit_price, supplier from {{ source('raw', 'db_materials_item_master') }}
