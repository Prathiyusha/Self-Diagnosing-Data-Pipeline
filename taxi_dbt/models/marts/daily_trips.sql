select
    pickup_date,
    count(*)                         as trip_count,
    round(sum(total_amount), 2)      as total_revenue,
    round(avg(fare_amount), 2)       as avg_fare,
    round(median(trip_distance), 2)  as median_distance_miles
from {{ ref('stg_trips') }}
group by pickup_date