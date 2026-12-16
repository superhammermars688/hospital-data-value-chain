-- General ledger (IF-25, monthly CSV): postings by account and cost centre.
select {{ csv('doc_no') }} as doc_no, cast({{ csv('posting_date', 'timestamp') }} as date) as posting_date,
       {{ csv('period') }} as period, {{ csv('account') }} as account, {{ csv('cost_centre') }} as cost_centre,
       {{ csv('amount', 'double') }} as amount, {{ csv('doc_type') }} as doc_type, {{ csv('text') }} as posting_text,
       file_name
from {{ source('raw', 'file_erp_gl_entries') }}
