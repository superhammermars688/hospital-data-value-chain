select cost_centre, name, kind, valid_from from {{ source('raw', 'db_erp_cost_centres') }}
