-- The national SynDRG catalogue (synthetic; modelled on published DRG catalogues).
select drg, label, mdc, partition, relative_weight, mean_los, base_rate from {{ source('raw', 'ref_drg_catalogue') }}
