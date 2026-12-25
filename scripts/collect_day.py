"""Run only when requested. Date is the US ranking date."""
import sys
from datetime import date
from batch_archive import register,check_and_run_batch_archive
from fastmoss_client import sync_enabled_categories
from media_pipeline import process_pending_videos
from script_batch import finish
from rebuild_dashboard import rebuild_dashboard

def run(batch):
    date.fromisoformat(batch)
    print(check_and_run_batch_archive())
    summary=sync_enabled_categories(date_str=batch,top_products=10,videos_per_product=5,cooldown_days=3)
    print(summary['api_calls'])
    if not any(row['products'] for row in summary['categories'].values()):
        print('No rankings for',batch)
        return
    stats=process_pending_videos(limit=350,batch=batch,whisper_model='small')
    print({k:v for k,v in stats.items() if k!='items'})
    print('Selected',register(batch))
    finish(batch)
    rebuild_dashboard()

if __name__=='__main__':
    run(sys.argv[1])
