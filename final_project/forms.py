# File: final_project/forms.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/6/2026
# Description: Validate department and course counts for planning requests.

from django import forms
from .models import PlanningRequest, get_department_choices


class UpdatePlanningRequestForm(forms.ModelForm):
    """Collect 0–5 courses in each category and require at least one course."""

    # Validate both counts before the create or update view saves them.
    department = forms.CharField(required=False)
    major_count = forms.IntegerField(min_value=0, max_value=5)
    hub_count = forms.IntegerField(min_value=0, max_value=5)

    def clean(self):
        """Validate the department and counts, requiring at least one course.

        Individual fields check their ranges before this method checks the total.
        """
        cleaned_data = super().clean()
        department = cleaned_data.get('department') or 'CS & Economics'
        if department not in [value for value, name in get_department_choices()]:
            raise forms.ValidationError('Choose a department from the list.')
        cleaned_data['department'] = department
        if cleaned_data.get('major_count') == 0 and cleaned_data.get('hub_count') == 0:
            raise forms.ValidationError('Choose at least one course.')
        return cleaned_data

    class Meta:
        """Use the department and course count fields from PlanningRequest."""
        model = PlanningRequest
        fields = ['department', 'major_count', 'hub_count']
