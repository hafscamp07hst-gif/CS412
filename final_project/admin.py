# File: final_project/admin.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/5/2026
# Description: Register the four planner models with Django admin.

from django.contrib import admin
from .models import Course, CourseOffering, PlanningRequest, AlreadyTakenCourse


admin.site.register(Course)
admin.site.register(CourseOffering)
admin.site.register(PlanningRequest)
admin.site.register(AlreadyTakenCourse)
