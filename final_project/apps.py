# File: final_project/apps.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/5/2026
# Description: Configure the course planner application.

from django.apps import AppConfig


class FinalProjectConfig(AppConfig):
    """Register the final_project application with Django."""

    # Match the primary key type in the existing migrations.
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'final_project'
