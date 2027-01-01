import django_filters
from django.utils import timezone
from .models import Task


class TaskFilter(django_filters.FilterSet):
    due_before = django_filters.DateTimeFilter(field_name='due_date', lookup_expr='lte')
    due_after = django_filters.DateTimeFilter(field_name='due_date', lookup_expr='gte')
    is_overdue = django_filters.BooleanFilter(method='filter_overdue')

    class Meta:
        model = Task
        fields = ['status', 'priority', 'task_type', 'due_before', 'due_after', 'is_overdue']

    def filter_overdue(self, queryset, name, value):
        now = timezone.now()
        overdue_q = queryset.filter(due_date__lt=now).exclude(status=Task.Status.COMPLETED)
        if value:
            return overdue_q
        return queryset.exclude(pk__in=overdue_q.values('pk'))