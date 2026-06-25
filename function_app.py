from __future__ import annotations

import logging

import azure.functions as func

from ckan_dedup import run_from_env

app = func.FunctionApp()


@app.timer_trigger(
    schedule="%CKAN_TIMER_SCHEDULE%",
    arg_name="mytimer",
    run_on_startup=False,
    use_monitor=True,
)
def deduplicate_ckan(mytimer: func.TimerRequest) -> None:
    logger = logging.getLogger("ckan_dedup")

    if mytimer.past_due:
        logger.warning("Timer trigger is past due")

    run_from_env(logger=logger)
