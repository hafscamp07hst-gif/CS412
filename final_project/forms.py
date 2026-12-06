# File: final_project/forms.py
# Author: Sung Tae Hwang (sthwang@bu.edu), 12/5/2026
# Description: Validate course counts for new and edited planning requests.

from django import forms
from .models import PlanningRequest


class UpdatePlanningRequestForm(forms.ModelForm):
    """Collect 0–5 courses in each category and require at least one course."""

    # Validate both counts before the create or update view saves them.
    major_count = forms.IntegerField(min_value=0, max_value=5)
    hub_count = forms.IntegerField(min_value=0, max_value=5)

    def clean(self):
        """Return validated counts, rejecting a request with no courses.

        Individual fields check their ranges before this method checks the total.
        """
        cleaned_data = super().clean()
        if cleaned_data.get('major_count') == 0 and cleaned_data.get('hub_count') == 0:
            raise forms.ValidationError('Choose at least one course.')
        return cleaned_data

    class Meta:
        """Associate the form with the editable PlanningRequest counts."""
        model = PlanningRequest
        fields = ['major_count', 'hub_count']
