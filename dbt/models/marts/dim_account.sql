-- General-ledger accounts (cost types and revenue).
select account, label as account_label, account_type from {{ ref('stg_db__account') }}
