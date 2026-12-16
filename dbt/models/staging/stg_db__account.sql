select account, label, type as account_type from {{ source('raw', 'db_erp_accounts') }}
