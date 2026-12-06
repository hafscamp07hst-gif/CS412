# File: final_project/models.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/5/2026
# Description: Store catalog data, meeting options, and planning selections.

import csv
from django.conf import settings
from django.db import models


class Course(models.Model):
    """Store information about one course."""

    # Store catalog information shared by every section of this course.
    code = models.CharField(max_length=16)
    title = models.TextField()
    credits = models.IntegerField()
    category = models.CharField(
        max_length=10,
        choices=[
            ('major', 'Major'),
            ('hub', 'Hub'),
            ('other', 'Other CS'),
        ]
    )
    # Store Hub codes such as CT;WIC and the official course reference.
    hub_units = models.TextField(blank=True)
    source_url = models.URLField(blank=True)
    offering_note = models.TextField(blank=True)

    def __str__(self):
        """Return the course code and title."""
        return self.code + ' ' + self.title


class CourseOffering(models.Model):
    """Store one meeting in a complete lecture/lab registration option."""

    # One Course can have many meeting records.
    course = models.ForeignKey(Course, on_delete=models.CASCADE)
    section = models.CharField(max_length=10)
    semester = models.CharField(max_length=20, default='Spring 2027')
    # An option such as A1+B1 groups a lecture with its required discussion.
    option = models.CharField(max_length=100, default='Selected')
    days = models.CharField(max_length=10)
    start_time = models.TimeField()
    end_time = models.TimeField()

    def __str__(self):
        """Return the course code and section."""
        return self.course.code + ' ' + self.section


class PlanningRequest(models.Model):
    """Store the selections for one planning request."""

    # Keep the form selections used to generate this request's schedules.
    major_count = models.IntegerField()
    hub_count = models.IntegerField()
    hub_units = models.TextField(blank=True)

    def __str__(self):
        """Return the request number."""
        return 'Request ' + str(self.pk)


class AlreadyTakenCourse(models.Model):
    """Store a course already taken for one planning request."""

    # Link one completed Course to one PlanningRequest.
    planning_request = models.ForeignKey(
        PlanningRequest,
        on_delete=models.CASCADE
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE
    )

    def __str__(self):
        """Return the request and course."""
        return str(self.planning_request) + ' - ' + str(self.course)


def load_data():
    """Read the saved course and offering CSV files from the Django shell.

    No arguments are required; settings.BASE_DIR locates the files.
    Keep existing Course PKs and replace their Spring 2027 meeting options.
    Run this manually to load data, rather than during a web request.
    """
    # Load Courses first so each offering can reference an existing Course.
    filename = settings.BASE_DIR / 'final_project' / 'data' / 'courses.csv'
    with open(filename, newline='', encoding='utf-8') as file:
        rows = csv.DictReader(file)
        for row in rows:
            # Update by code to preserve existing Course PKs and taken links.
            course = Course.objects.filter(code=row['code']).first()
            if not course:
                course = Course(code=row['code'])
            course.title = row['title']
            course.credits = int(row['credits'])
            course.category = row['category']
            course.hub_units = row['hub_units']
            course.source_url = row['source_url']
            course.offering_note = row['offering_note']
            course.save()
            CourseOffering.objects.filter(course=course, semester='Spring 2027').delete()

    # Resolve each CSV course code to the Course used by the offering's FK.
    filename = settings.BASE_DIR / 'final_project' / 'data' / 'offerings.csv'
    with open(filename, newline='', encoding='utf-8') as file:
        rows = csv.DictReader(file)
        for row in rows:
            course = Course.objects.get(code=row['course'])
            meeting = CourseOffering(
                course=course, semester=row['semester'], option=row['option'],
                section=row['section'], days=row['days'],
                start_time=row['start_time'], end_time=row['end_time']
            )
            meeting.save()
    print('Course catalog and Spring 2027 meeting options loaded.')
