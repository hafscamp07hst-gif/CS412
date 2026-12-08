# File: final_project/views.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/6/2026
# Description: Browse BU courses and generate Spring 2027 schedules.

from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404, HttpResponseBadRequest
from django.views.generic import ListView, DetailView, UpdateView, DeleteView
from django.urls import reverse
from .models import Course, CourseOffering, PlanningRequest, AlreadyTakenCourse, get_department_choices
from .forms import UpdatePlanningRequestForm

HUB_NAMES = {
    'AE': 'Aesthetic Exploration',
    'CI': 'Creativity / Innovation',
    'CT': 'Critical Thinking',
    'DME': 'Digital / Multimedia Expression',
    'ER': 'Ethical Reasoning',
    'FWS': 'First-Year Writing Seminar',
    'GCI': 'Global Citizenship and Intercultural Literacy',
    'HC': 'Historical Consciousness',
    'IIC': 'The Individual in Community',
    'OSC': 'Oral and/or Signed Communication',
    'PI': "Philosophical Inquiry and Life's Meanings",
    'QR1': 'Quantitative Reasoning I',
    'QR2': 'Quantitative Reasoning II',
    'RIL': 'Research and Information Literacy',
    'SCI1': 'Scientific Inquiry I',
    'SCI2': 'Scientific Inquiry II',
    'SI1': 'Social Inquiry I',
    'SI2': 'Social Inquiry II',
    'TWC': 'Teamwork / Collaboration',
    'WIC': 'Writing-Intensive Course',
    'WRI': 'Writing, Research, and Inquiry',
}


def get_hub_names(hub_units):
    """Return display names for hub_units, a semicolon-separated string of Hub codes."""
    names = []
    for unit in hub_units.split(';'):
        if unit.strip():
            names.append(HUB_NAMES.get(unit.strip(), unit.strip()))
    return names


def course_category(course, department):
    """Return major, hub, or other for the selected department.

    course is a Course record; department is the value from the selection form.
    """
    if department == 'CS & Economics':
        return course.category
    if course.department == department:
        return 'major'
    if course.hub_units:
        return 'hub'
    return 'other'


def read_selections(data):
    """Return the selected Hub codes and already-taken Course PKs.

    data contains the checkbox names submitted through GET or POST.
    """
    selected_hubs = []
    taken_ids = []
    for code in HUB_NAMES:
        if 'hub_' + code in data:
            selected_hubs.append(code)
    for course in Course.objects.all():
        if 'taken_' + str(course.pk) in data:
            taken_ids.append(course.pk)
    return selected_hubs, taken_ids


def selection_context(data, selected_hubs, taken_ids):
    """Build the context for the course-selection form.

    data supplies counts and search text; selected_hubs contains Hub codes,
    and taken_ids contains the Course PKs that should remain checked.
    """
    search = data.get('taken_search', '').strip()
    matches = Course.objects.all().order_by('code')
    if search:
        matches = matches.filter(code__icontains=search) | matches.filter(title__icontains=search)
    # Keep checked courses visible even when they do not match the search.
    courses = []
    for course in Course.objects.all().order_by('code'):
        if course.pk in taken_ids:
            courses.append(course)
    match_count = 0
    for course in matches:
        if course.pk not in taken_ids:
            match_count += 1
            if match_count <= 50:
                courses.append(course)
    return {
        'course_counts': ['0', '1', '2', '3', '4', '5'],
        'department_choices': get_department_choices(),
        'department': data.get('department', 'CS & Economics'),
        'major_count': data.get('major_count', '1'),
        'hub_count': data.get('hub_count', '1'),
        'hub_choices': HUB_NAMES.items(), 'selected_hubs': selected_hubs,
        'taken_ids': taken_ids, 'courses': courses, 'taken_search': search,
        'more_courses': match_count > 50,
    }


# Keep form selections when searching; Generate saves a new request.
def select_courses(request):
    """Display selections or save a new planning request.

    request supplies the form values and session. A valid Generate POST
    saves the request and taken-course links, then redirects to its results.
    """
    data = request.POST if request.method == 'POST' else request.GET
    selected_hubs, taken_ids = read_selections(data)
    context = selection_context(data, selected_hubs, taken_ids)
    form = UpdatePlanningRequestForm()
    if request.method == 'POST' and request.POST.get('action') != 'search':
        form = UpdatePlanningRequestForm(data)
        if form.is_valid():
            # Add the checkbox values before saving the ModelForm instance.
            planning_request = form.save(commit=False)
            planning_request.hub_units = ';'.join(selected_hubs)
            planning_request.save()
            # Each link connects this request to one completed Course.
            for course in Course.objects.all():
                if course.pk in taken_ids:
                    taken_course = AlreadyTakenCourse(planning_request=planning_request, course=course)
                    taken_course.save()
            # Remember which requests belong to this browser session.
            request_ids = request.session.get('planning_request_ids', [])
            request_ids.append(planning_request.pk)
            request.session['planning_request_ids'] = request_ids
            request.session.set_expiry(0)
            return redirect('final_project:planning_request_detail', pk=planning_request.pk)
    context['form'] = form
    return render(request, 'final_project/select_courses.html', context)


def meetings_conflict(first_meetings, second_meetings):
    """Return True when two lists of meetings share a day and overlap.

    first_meetings and second_meetings contain CourseOffering objects.
    Check every pair; one meeting may start exactly when another ends.
    """
    for first in first_meetings:
        for second in second_meetings:
            if first.start_time < second.end_time and second.start_time < first.end_time:
                for day in 'MTWRFSU':
                    if day in first.days and day in second.days:
                        return True
    return False


# Meetings in the same option must be selected together.
def generate_schedules(planning_request):
    """Build up to five different schedules for planning_request.

    planning_request contains the department, course counts, and required Hub codes.
    Its AlreadyTakenCourse records identify the courses to skip. Keep every meeting
    in a section option together and stop after checking 30,000 partial plans.
    Return the schedules and a search_limited flag.
    """
    taken_ids = []
    for taken in AlreadyTakenCourse.objects.filter(planning_request=planning_request):
        taken_ids.append(taken.course_id)
    required_hubs = []
    for unit in planning_request.hub_units.split(';'):
        if unit.strip():
            required_hubs.append(unit.strip())

    # Read Spring 2027 meetings once and group them by course and option.
    options = {}
    for meeting in CourseOffering.objects.filter(semester='Spring 2027').order_by('course_id', 'option', 'section', 'start_time'):
        if meeting.course_id not in options:
            options[meeting.course_id] = {}
        if meeting.option not in options[meeting.course_id]:
            options[meeting.course_id][meeting.option] = []
        options[meeting.course_id][meeting.option].append(meeting)

    # Exclude completed, unavailable and unneeded course categories.
    candidates = []
    for course in Course.objects.all().order_by('code'):
        if course.pk in taken_ids or course.pk not in options:
            continue
        category = course_category(course, planning_request.department)
        if category == 'other':
            continue
        if category == 'major' and planning_request.major_count == 0:
            continue
        if category == 'hub' and planning_request.hub_count == 0:
            continue
        hubs = course.hub_units.split(';')
        if category == 'hub' and required_hubs:
            matches = False
            for unit in required_hubs:
                if unit in hubs:
                    matches = True
            if not matches:
                continue
        candidates.append({'course': course, 'category': category, 'options': list(options[course.pk].values()), 'hubs': hubs})

    results = []
    seen = []
    used = {}
    checked = 0
    search_limited = False
    # Prefer Hub coverage and courses used less often in previous results.
    for attempt in range(5):
        ranked = []
        for index, candidate in enumerate(candidates):
            score = 0
            for unit in required_hubs:
                if unit in candidate['hubs']:
                    score += 1
            ranked.append((-score, used.get(candidate['course'].pk, 0), candidate['course'].code, index))
        ordered = []
        for score, count, code, index in sorted(ranked):
            ordered.append(candidates[index])
        candidates = ordered
        # Count remaining courses and Hub codes to skip impossible choices.
        remaining = [{'major': 0, 'hub': 0, 'hubs': []}]
        for candidate in reversed(candidates):
            previous = remaining[0]
            item = {'major': previous['major'], 'hub': previous['hub'], 'hubs': list(previous['hubs'])}
            item[candidate['category']] += 1
            for unit in candidate['hubs']:
                if unit not in item['hubs']:
                    item['hubs'].append(unit)
            remaining.insert(0, item)

        # Each pending plan is a partial schedule that can still be extended.
        pending = [{'index': 0, 'courses': [], 'major_count': 0, 'hub_count': 0, 'credits': 0, 'hub_units': []}]
        found = False
        while pending and checked < 30000:
            plan = pending.pop()
            checked += 1
            index = plan['index']
            if plan['major_count'] == planning_request.major_count and plan['hub_count'] == planning_request.hub_count:
                covers = bool(plan['courses'])
                for unit in required_hubs:
                    if unit not in plan['hub_units']:
                        covers = False
                # Use Course PKs to avoid repeating the same course combination.
                key = sorted(item['course'].pk for item in plan['courses'])
                if covers and key not in seen:
                    seen.append(key)
                    results.append(plan)
                    for item in plan['courses']:
                        pk = item['course'].pk
                        used[pk] = used.get(pk, 0) + 1
                    found = True
                    break
                continue
            if index >= len(candidates):
                continue
            if plan['major_count'] + remaining[index]['major'] < planning_request.major_count:
                continue
            if plan['hub_count'] + remaining[index]['hub'] < planning_request.hub_count:
                continue
            possible = True
            for unit in required_hubs:
                if unit not in plan['hub_units'] and unit not in remaining[index]['hubs']:
                    possible = False
            if not possible:
                continue
            candidate = candidates[index]
            course = candidate['course']
            category = candidate['category']
            # Keep a branch that skips this course before trying its options.
            pending.append({
                'index': index + 1, 'courses': plan['courses'],
                'major_count': plan['major_count'], 'hub_count': plan['hub_count'],
                'credits': plan['credits'], 'hub_units': plan['hub_units'],
            })
            if category == 'major' and plan['major_count'] >= planning_request.major_count:
                continue
            if category == 'hub' and plan['hub_count'] >= planning_request.hub_count:
                continue
            # Do not put multiple WR 151/152/153 courses in one result.
            similar = False
            for item in plan['courses']:
                if course.code.startswith('CAS WR15') and item['course'].code.startswith('CAS WR15'):
                    similar = True
            if similar:
                continue
            # Compare each complete option with every course already selected.
            for meetings in reversed(candidate['options']):
                conflict = False
                for item in plan['courses']:
                    if meetings_conflict(item['meetings'], meetings):
                        conflict = True
                if conflict:
                    continue
                new_plan = {
                    'index': index + 1,
                    'courses': plan['courses'] + [{'course': course, 'category': category, 'meetings': meetings, 'hub_names': get_hub_names(course.hub_units)}],
                    'major_count': plan['major_count'], 'hub_count': plan['hub_count'],
                    'credits': plan['credits'] + course.credits,
                    'hub_units': plan['hub_units'] + candidate['hubs'],
                }
                new_plan[category + '_count'] += 1
                pending.append(new_plan)
        if not found:
            search_limited = bool(pending) and checked >= 30000
            break
    for schedule in results:
        schedule['department'] = planning_request.department
    return {'schedules': results, 'search_limited': search_limited}


def schedule_display(schedule, selected_hubs):
    """Add weekly meeting positions and Hub coverage to schedule.

    schedule is a dictionary containing courses and meetings. selected_hubs is
    a semicolon-separated string of Hub codes. Return the updated dictionary.
    """
    days = [('M', 'Monday'), ('T', 'Tuesday'), ('W', 'Wednesday'), ('R', 'Thursday'), ('F', 'Friday'), ('S', 'Saturday'), ('U', 'Sunday')]
    table = []
    for code, name in days:
        entries = []
        for item in schedule['courses']:
            for meeting in item['meetings']:
                if code in meeting.days:
                    entries.append({'course': item['course'], 'meeting': meeting, 'category': item.get('category', item['course'].category)})
        if entries or code in 'MTWRF':
            table.append({'day': name, 'entries': entries})
    coverage = []
    for code in selected_hubs.split(';'):
        if not code:
            continue
        courses = []
        for item in schedule['courses']:
            if code in item['course'].hub_units.split(';'):
                courses.append(item['course'])
        coverage.append({'name': HUB_NAMES.get(code, code), 'courses': courses})
    first_hour = 8
    last_hour = 18
    for day in table:
        for entry in day['entries']:
            meeting = entry['meeting']
            first_hour = min(first_hour, meeting.start_time.hour)
            last_hour = max(last_hour, meeting.end_time.hour + 1)
    # One minute equals one pixel in the weekly timetable.
    for day in table:
        for entry in day['entries']:
            meeting = entry['meeting']
            start = meeting.start_time.hour * 60 + meeting.start_time.minute
            end = meeting.end_time.hour * 60 + meeting.end_time.minute
            entry['top'] = start - first_hour * 60
            entry['height'] = end - start
    schedule['hours'] = []
    for hour in range(first_hour, last_hour):
        schedule['hours'].append({'label': str(hour) + ':00', 'top': (hour - first_hour) * 60})
    schedule['height'] = (last_hour - first_hour) * 60
    schedule['week'] = table
    schedule['coverage'] = coverage
    return schedule


class CourseListView(ListView):
    """Search courses and filter by department and exact Hub area."""
    model = Course
    template_name = 'final_project/course_list.html'
    context_object_name = 'courses'
    paginate_by = 25

    def get_queryset(self):
        """Return courses matching department, category, text and an exact Hub code."""
        courses = super().get_queryset().order_by('code')
        department = self.request.GET.get('department', '')
        if department:
            courses = courses.filter(department=department)
        category = self.request.GET.get('category', '')
        query = self.request.GET.get('q', '').strip()
        if query:
            courses = courses.filter(code__icontains=query) | courses.filter(title__icontains=query)
        # Match a complete Hub code, so CI does not also match SCI1.
        hub = self.request.GET.get('hub', '')
        matches = []
        for course in courses:
            if category in ['major', 'hub', 'other'] and course_category(course, department or 'CS & Economics') != category:
                continue
            if not hub or hub in course.hub_units.split(';'):
                matches.append(course)
        return matches

    def get_context_data(self, **kwargs):
        """Add filter choices and current values to the template context.

        kwargs contains extra context supplied by the generic view.
        """
        context = super().get_context_data(**kwargs)
        context['hub_choices'] = HUB_NAMES.items()
        context['department_choices'] = get_department_choices()[1:]
        for field in ['department', 'category', 'hub', 'q']:
            context[field] = self.request.GET.get(field, '')
        return context


class CourseDetailView(DetailView):
    """Display catalog information and complete Spring 2027 section options."""
    model = Course
    template_name = 'final_project/course_detail.html'
    context_object_name = 'course'

    def get_context_data(self, **kwargs):
        """Add Hub names and grouped meeting options for self.object.

        kwargs contains extra context; self.object is the Course selected by PK.
        """
        context = super().get_context_data(**kwargs)
        options = {}
        for meeting in CourseOffering.objects.filter(course=self.object, semester='Spring 2027').order_by('option', 'section', 'start_time'):
            if meeting.option not in options:
                options[meeting.option] = []
            options[meeting.option].append(meeting)
        context['options'] = options.items()
        context['hub_names'] = get_hub_names(self.object.hub_units)
        return context


class PlanningRequestDetailView(DetailView):
    """Generate schedules and report credits, meetings, and Hub coverage."""
    model = PlanningRequest
    template_name = 'final_project/planning_request_detail.html'
    context_object_name = 'planning_request'

    def get_queryset(self):
        """Return only requests whose PKs belong to self.request's browser session."""
        request_ids = self.request.session.get('planning_request_ids', [])
        return super().get_queryset().filter(pk__in=request_ids)


    def get_context_data(self, **kwargs):
        """Generate schedules and add timetable and Hub reports to the context.

        kwargs contains extra context; self.object is the owned PlanningRequest.
        """
        context = super().get_context_data(**kwargs)
        context['hub_names'] = get_hub_names(self.object.hub_units)
        context['taken_courses'] = AlreadyTakenCourse.objects.filter(planning_request=self.object)
        result = generate_schedules(self.object)
        schedules = []
        for schedule in result['schedules']:
            schedules.append(schedule_display(schedule, self.object.hub_units))
        context['schedules'] = schedules
        context['search_limited'] = result['search_limited']
        # Remember this request for the Back to schedule results link.
        if self.request.session.get('last_planning_request_id') != self.object.pk:
            self.request.session['last_planning_request_id'] = self.object.pk
            self.request.session.set_expiry(0)
        return context


class PlanningRequestUpdateView(UpdateView):
    """Edit request conditions and regenerate schedules using the same PK."""
    model = PlanningRequest
    form_class = UpdatePlanningRequestForm
    template_name = 'final_project/update_planning_request_form.html'
    context_object_name = 'planning_request'

    def get_queryset(self):
        """Return only requests whose PKs belong to self.request's browser session."""
        request_ids = self.request.session.get('planning_request_ids', [])
        return super().get_queryset().filter(pk__in=request_ids)


    def get_context_data(self, **kwargs):
        """Add the current selections or submitted values to the context.

        kwargs may include a bound form with errors. Keep checked courses
        visible when the user searches or corrects a submission.
        """
        context = super().get_context_data(**kwargs)
        if self.request.method == 'POST':
            data = self.request.POST
            selected_hubs, taken_ids = read_selections(data)
        else:
            data = {
                'department': self.object.department,
                'major_count': str(self.object.major_count),
                'hub_count': str(self.object.hub_count),
                'taken_search': self.request.GET.get('taken_search', ''),
            }
            selected_hubs = self.object.hub_units.split(';')
            taken_ids = []
            for taken in AlreadyTakenCourse.objects.filter(planning_request=self.object):
                taken_ids.append(taken.course_id)
        context.update(selection_context(data, selected_hubs, taken_ids))
        return context

    def post(self, request, *args, **kwargs):
        """Search courses without saving, or process request's update form.

        args and kwargs are generic-view arguments, including the URL PK.
        """
        if request.POST.get('action') == 'search':
            self.object = self.get_object()
            return self.render_to_response(self.get_context_data(form=self.get_form()))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        """Save validated form counts and replace the taken-course links.

        form is the valid ModelForm. Hub and taken-course checkboxes come
        from self.request.POST; return the normal UpdateView redirect.
        """
        selected_hubs, taken_ids = read_selections(self.request.POST)
        form.instance.hub_units = ';'.join(selected_hubs)
        response = super().form_valid(form)
        # Replace old links so unchecked courses are no longer excluded.
        AlreadyTakenCourse.objects.filter(planning_request=self.object).delete()
        for course in Course.objects.all():
            if course.pk in taken_ids:
                taken = AlreadyTakenCourse(planning_request=self.object, course=course)
                taken.save()
        return response

    def get_success_url(self):
        """Return the results URL for self.object, the updated PlanningRequest."""
        return reverse('final_project:planning_request_detail', kwargs={'pk': self.object.pk})


class PlanningRequestDeleteView(DeleteView):
    """Confirm deletion of a request and its already-taken course links."""
    model = PlanningRequest
    template_name = 'final_project/delete_planning_request_form.html'
    context_object_name = 'planning_request'

    def get_queryset(self):
        """Return only requests whose PKs belong to self.request's browser session."""
        request_ids = self.request.session.get('planning_request_ids', [])
        return super().get_queryset().filter(pk__in=request_ids)


    def get_success_url(self):
        """Return the selection URL after deleting self.object, the owned request."""
        return reverse('final_project:select_courses')


# Store meeting PKs in the session instead of model objects.
def save_schedule(request):
    """Validate and save a generated timetable in the browser session.

    request supplies the planning request PK, meeting fields and Hub codes.
    Only accept a complete result generated for a request in this session.
    """
    if request.method == 'POST':
        request_id = request.POST.get('planning_request_id', '')
        owned_ids = request.session.get('planning_request_ids', [])
        if request_id not in [str(pk) for pk in owned_ids]:
            raise Http404('This planning request is not in your session.')
        planning_request = get_object_or_404(PlanningRequest, pk=request_id)
        submitted = []
        for key in request.POST:
            if key.startswith('meeting_'):
                submitted.append(key)
        submitted.sort()

        # Compare the hidden fields with a complete server-generated schedule.
        meeting_ids = []
        result = generate_schedules(planning_request)
        for schedule in result['schedules']:
            ids = []
            for item in schedule['courses']:
                for meeting in item['meetings']:
                    ids.append(meeting.pk)
            fields = sorted('meeting_' + str(pk) for pk in ids)
            if submitted == fields:
                meeting_ids = sorted(ids)
        if not meeting_ids or request.POST.get('hub_units', '') != planning_request.hub_units:
            return HttpResponseBadRequest(
                'This schedule has changed. Return to your schedule results and try again.'
            )

        # Do not add the same meeting selection twice.
        saved_schedules = request.session.get('saved_schedules', [])
        for saved in saved_schedules:
            if saved['meeting_ids'] == meeting_ids:
                return redirect('final_project:saved_schedules')
        # Keep bookmark IDs stable when another bookmark is deleted.
        next_id = request.session.get('next_saved_schedule_id', 1)
        saved_schedules.append({
            'id': next_id,
            'meeting_ids': meeting_ids,
            'hub_units': planning_request.hub_units,
            'department': planning_request.department,
        })
        request.session['saved_schedules'] = saved_schedules
        request.session['next_saved_schedule_id'] = next_id + 1
        request.session.set_expiry(0)
    return redirect('final_project:saved_schedules')


def get_saved_schedule(saved):
    """Build a timetable from saved, a schedule dictionary in the session.

    Use saved['meeting_ids'] to find the meetings and count each course's credits
    once. Return None if any of the saved meetings no longer exists.
    """
    courses = {}
    credits = 0
    department = saved.get('department', 'CS & Economics')
    for meeting_id in saved['meeting_ids']:
        meeting = CourseOffering.objects.filter(pk=meeting_id).first()
        if not meeting:
            return None
        if meeting.course_id not in courses:
            course = meeting.course
            courses[course.pk] = {
                'course': course, 'meetings': [], 'sections': [],
                'category': course_category(course, department),
                'hub_names': get_hub_names(course.hub_units),
            }
            credits += course.credits
        courses[meeting.course_id]['meetings'].append(meeting)
        if meeting.section not in courses[meeting.course_id]['sections']:
            courses[meeting.course_id]['sections'].append(meeting.section)
    schedule = {'courses': list(courses.values()), 'credits': credits, 'department': department}
    schedule = schedule_display(schedule, saved['hub_units'])
    schedule['saved_id'] = saved['id']
    return schedule


def saved_schedules(request):
    """Display the timetables stored in request.session.

    Include a return link to the latest owned request and identify bookmarks
    whose meeting records are no longer available.
    """
    schedules = []
    number = 0
    for saved in request.session.get('saved_schedules', []):
        number += 1
        schedule = get_saved_schedule(saved)
        if schedule:
            # Display list positions while keeping stable IDs for delete links.
            schedule['saved_number'] = number
            schedules.append(schedule)
        else:
            schedules.append({'saved_id': saved['id'], 'saved_number': number, 'unavailable': True})
    context = {
        'schedules': schedules, 'saved_count': len(schedules),
        'last_planning_request': PlanningRequest.objects.filter(
            pk=request.session.get('last_planning_request_id'),
            pk__in=request.session.get('planning_request_ids', []),
        ).first(),
    }
    return render(request, 'final_project/saved_schedules.html', context)


# Remove a bookmark only after the confirmation form is submitted.
def delete_saved_schedule(request, pk):
    """Confirm or remove one saved timetable from request.session.

    pk is the bookmark ID. GET shows confirmation; POST removes the bookmark
    without deleting the Course or PlanningRequest records.
    """
    saved_schedules = request.session.get('saved_schedules', [])
    selected = None
    number = 0
    saved_number = 0
    for saved in saved_schedules:
        number += 1
        if saved['id'] == pk:
            selected = saved
            saved_number = number
    if not selected:
        return redirect('final_project:saved_schedules')
    if request.method == 'POST':
        remaining = []
        for saved in saved_schedules:
            if saved['id'] != pk:
                remaining.append(saved)
        request.session['saved_schedules'] = remaining
        return redirect('final_project:saved_schedules')
    context = {'saved_id': pk, 'saved_number': saved_number, 'schedule': get_saved_schedule(selected)}
    return render(request, 'final_project/delete_saved_schedule.html', context)
