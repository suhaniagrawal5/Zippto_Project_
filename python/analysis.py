import json
import numpy as np
import pandas as pd
from scipy import stats

def main():
    od = pd.read_csv('data/orders.csv', low_memory=False)
    st = pd.read_csv('data/stores.csv')
    cu = pd.read_csv('data/customers.csv')
    ex = pd.read_csv('data/experiment_assignment.csv')
    cr = pd.read_csv('data/cost_rider_by_hour.csv')
    with open('data/cost_sheet.json') as f:
        cs = json.load(f)

    raw_count = len(od)
    utc_count = int(od['created_at'].astype(str).str.endswith('Z').sum())

    od_no_test = od[od['is_test'] == False].copy()
    is_utc = od_no_test['created_at'].astype(str).str.endswith('Z')
    ts_ist = pd.Series(index=od_no_test.index, dtype='datetime64[ns]')
    ts_ist.loc[is_utc] = pd.to_datetime(od_no_test.loc[is_utc, 'created_at'], utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None)
    ts_ist.loc[~is_utc] = pd.to_datetime(od_no_test.loc[~is_utc, 'created_at'])
    od_no_test['created_at_ist'] = ts_ist

    city_map = {
        'bengaluru': 'Bengaluru', 'bangalore': 'Bengaluru', 'blr': 'Bengaluru',
        'mumbai': 'Mumbai', 'bombay': 'Mumbai',
        'gurugram': 'Gurugram', 'gurgaon': 'Gurugram',
        'hyderabad': 'Hyderabad', 'hyd': 'Hyderabad'
    }
    od_no_test['city_clean'] = od_no_test['city'].astype(str).str.strip().str.lower().map(city_map)

    refunds_df = od_no_test[od_no_test['status'] == 'REFUNDED'].drop_duplicates(subset=['order_id']).copy()
    refund_map = refunds_df.set_index('order_id')['gmv'].abs().to_dict()

    deliv_raw = od_no_test[od_no_test['status'] == 'DELIVERED'].copy()
    dups_removed = int(deliv_raw.duplicated(subset=['order_id']).sum())
    deliv = deliv_raw.drop_duplicates(subset=['order_id'], keep='first').copy()

    deliv['refund_gmv'] = deliv['order_id'].map(refund_map).fillna(0.0)
    deliv['net_gmv'] = deliv['gmv'] - deliv['refund_gmv']
    deliv['hour'] = deliv['created_at_ist'].dt.hour
    deliv['is_night'] = deliv['hour'].isin([0, 1, 2, 3])
    deliv['hour_band'] = np.where(
        deliv['is_night'], 'Night (00-04)',
        np.where(deliv['hour'].isin([4, 5, 22, 23]), 'Shoulder (22-24, 04-06)', 'Day (06-22)')
    )
    launch_dt = pd.Timestamp('2026-09-28 00:00:00')
    deliv['since_launch'] = deliv['created_at_ist'] >= launch_dt
    deliv['week_start'] = (
        deliv['created_at_ist'].dt.normalize()
        - pd.to_timedelta(deliv['created_at_ist'].dt.weekday, unit='D')
    ).dt.strftime('%Y-%m-%d')
    deliv['on_time'] = deliv['delivered_minutes'] <= deliv['promised_minutes']

    deliv = deliv.merge(cr, on='hour', how='left')
    deliv = deliv.merge(st[['store_id', 'night_enabled']], on='store_id', how='left')
    deliv = deliv.merge(ex[['customer_id', 'experiment_group']], on='customer_id', how='left')

    gm_rate = cs['gross_margin_on_goods']
    pkg_cost = cs['packaging_cost_per_order']
    store_night_cost = cs['night_store_cost_per_store_per_night_inr']

    deliv['net_revenue'] = gm_rate * (deliv['gmv'] - deliv['discount']) + deliv['delivery_fee']
    deliv['variable_cm'] = deliv['net_revenue'] - deliv['rider_cost_per_order'] - pkg_cost

    sl = deliv[deliv['since_launch']].copy()
    sl_night = sl[sl['is_night']].copy()
    sl_day = sl[~sl['is_night']].copy()

    max_date = deliv['created_at_ist'].dt.normalize().max()
    n_nights = (max_date - launch_dt).days + 1
    night_stores = st[st['night_enabled'] == True]
    total_night_store_cost = len(night_stores) * n_nights * store_night_cost

    cm_night_per_order = (sl_night['variable_cm'].sum() - total_night_store_cost) / len(sl_night)
    cm_day_per_order = sl_day['variable_cm'].mean()

    ex_orders = sl_night.groupby('customer_id').size().rename('night_orders')
    ex_df = ex.merge(ex_orders, on='customer_id', how='left')
    ex_df['night_orders'] = ex_df['night_orders'].fillna(0)
    fd = ex_df[ex_df['experiment_group'] == 'free_delivery']['night_orders']
    ct = ex_df[ex_df['experiment_group'] == 'control']['night_orders']
    t_stat, p_val = stats.ttest_ind(fd, ct, equal_var=False)

    summary = {
        'raw_rows': raw_count,
        'cleaned_delivered_orders_16w': int(len(deliv)),
        'utc_raw_rows': utc_count,
        'duplicate_delivered_removed': dups_removed,
        'night_share_pct_since_launch': round(float(100 * sl['is_night'].mean()), 2),
        'aov_night': round(float(sl_night['gmv'].mean()), 2),
        'aov_day': round(float(sl_day['gmv'].mean()), 2),
        'on_time_night_pct': round(float(100 * sl_night['on_time'].mean()), 2),
        'on_time_day_pct': round(float(100 * sl_day['on_time'].mean()), 2),
        'cm_night_per_order': round(float(cm_night_per_order), 2),
        'cm_day_per_order': round(float(cm_day_per_order), 2),
        'night_store_fixed_cost_total_inr': float(total_night_store_cost),
        'exp_free_delivery_mean': round(float(fd.mean()), 4),
        'exp_control_mean': round(float(ct.mean()), 4),
        'exp_lift_pct': round(float(100 * (fd.mean() - ct.mean()) / ct.mean()), 2),
        'exp_p_value': float(p_val),
    }
    with open('reports/summary_metrics.json', 'w') as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))

if __name__ == '__main__':
    main()
