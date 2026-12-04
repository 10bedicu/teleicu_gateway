import logging
from datetime import datetime

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from middleware.observation.types import DataDumpRequest, MonitorOptions
from middleware.observation.utils import get_data_for_s3_dump, make_data_dump_to_s3

logger = logging.getLogger(__name__)

# In minutes. Observations become eligible after AUTOMATED_OBSERVATIONS_INTERVAL and
# expire from redis after 2 hours, so this must leave room for a retry before expiry.
OBSERVATIONS_S3_DUMP_INTERVAL = 30


@shared_task
def observations_s3_dump():
    keys, data = get_data_for_s3_dump()
    if not data:
        logger.info("No observation data found for S3 dump.")
        return
    uploaded = make_data_dump_to_s3(
        request=DataDumpRequest(
            data=data,
            key=f"{settings.HOST_NAME}/{datetime.now()}.json",
            monitor_options=MonitorOptions(
                slug="s3_observations_dump",
                options={
                    "schedule": {
                        "type": "interval",
                        "value": OBSERVATIONS_S3_DUMP_INTERVAL,
                        "unit": "minute",
                    },
                },
            ),
        )
    )
    # failed uploads keep their keys so the next run retries them
    if uploaded:
        cache.delete_many(keys)
