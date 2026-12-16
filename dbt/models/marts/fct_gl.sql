-- General-ledger postings (actual cost and revenue) by account, cost centre and month.
select doc_no, posting_date, cast(period || '-01' as date) as month, account, cost_centre, amount, doc_type
from {{ ref('gl_entry') }}
