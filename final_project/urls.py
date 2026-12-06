# File: final_project/urls.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/5/2026
# Description: Map course pages and planning request actions to views.

from django.urls import path
from . import views

app_name = 'final_project'

urlpatterns = [
    path('', views.select_courses, name='select_courses'),
    # Session bookmarks and their save/delete actions.
    path('saved/', views.saved_schedules, name='saved_schedules'),
    path('saved/add/', views.save_schedule, name='save_schedule'),
    path('saved/<int:pk>/delete/', views.delete_saved_schedule, name='delete_saved_schedule'),
    # Catalog list and individual course information.
    path('courses/', views.CourseListView.as_view(), name='courses'),
    path('courses/<int:pk>/', views.CourseDetailView.as_view(), name='course_detail'),
    # Use the request PK for its results, update and delete pages.
    path('requests/<int:pk>/', views.PlanningRequestDetailView.as_view(), name='planning_request_detail'),
    path('requests/<int:pk>/update/', views.PlanningRequestUpdateView.as_view(), name='update_planning_request'),
    path('requests/<int:pk>/delete/', views.PlanningRequestDeleteView.as_view(), name='delete_planning_request'),
]
