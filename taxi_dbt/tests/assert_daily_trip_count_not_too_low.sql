-- Returns days with suspiciously few trips. Any row returned = test fails.
select pickup_date, trip_count
from {{ ref('daily_trips') }}
where trip_count < 40000