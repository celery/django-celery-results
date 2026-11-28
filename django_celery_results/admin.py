"""Result Task Admin interface."""

import logging

from celery import current_app as celery_app
from django.conf import settings
from django.contrib import admin, messages
from django.utils import dateformat, timezone
from django.utils.translation import gettext_lazy as _

from .models import GroupResult, TaskResult

logger = logging.getLogger(__name__)

try:
    ALLOW_EDITS = settings.DJANGO_CELERY_RESULTS['ALLOW_EDITS']
except (AttributeError, KeyError):
    ALLOW_EDITS = False
    pass

DATETIME_DISPLAY_FORMAT = 'Y-m-d H:i:s'


def _datetime_display(field_name, description):
    """Build an admin display method that shows a datetime with seconds.

    Django's default localized datetime format drops the seconds, which
    makes it hard to tell apart tasks that ran close to each other.
    """
    @admin.display(description=description, ordering=field_name)
    def display(self, obj):
        value = getattr(obj, field_name)
        if value is None:
            return None
        return dateformat.format(
            timezone.template_localtime(value), DATETIME_DISPLAY_FORMAT,
        )
    return display


class TaskResultAdmin(admin.ModelAdmin):
    """Admin-interface for results of tasks."""

    model = TaskResult
    date_hierarchy = 'date_done'
    list_display = ('task_id', 'periodic_task_name', 'task_name',
                    'date_done_display', 'status', 'worker')
    list_filter = ('status', 'date_done', 'periodic_task_name', 'task_name',
                   'worker')
    # The raw date fields stay read-only so subclasses whose fieldsets still
    # name them keep working when ALLOW_EDITS is enabled.
    readonly_fields = ('date_created', 'date_started', 'date_done',
                       'date_created_display', 'date_started_display',
                       'date_done_display', 'result', 'meta')
    search_fields = ('task_name', 'task_id', 'status', 'task_args',
                     'task_kwargs')
    fieldsets = (
        (None, {
            'fields': (
                'task_id',
                'task_name',
                'periodic_task_name',
                'status',
                'worker',
                'content_type',
                'content_encoding',
            ),
            'classes': ('extrapretty', 'wide')
        }),
        (_('Parameters'), {
            'fields': (
                'task_args',
                'task_kwargs',
            ),
            'classes': ('extrapretty', 'wide')
        }),
        (_('Result'), {
            'fields': (
                'result',
                'date_created_display',
                'date_started_display',
                'date_done_display',
                'traceback',
                'meta',
            ),
            'classes': ('extrapretty', 'wide')
        }),
    )
    actions = ['terminate_task']

    date_created_display = _datetime_display(
        'date_created', _('Created DateTime'))
    date_started_display = _datetime_display(
        'date_started', _('Started DateTime'))
    date_done_display = _datetime_display(
        'date_done', _('Completed DateTime'))

    def get_readonly_fields(self, request, obj=None):
        if ALLOW_EDITS:
            return self.readonly_fields
        else:
            return list({
                field.name for field in self.model._meta.fields
            } | set(self.readonly_fields))

    def terminate_task(self, request, queryset):
        """Terminate selected tasks."""
        task_ids = list(queryset.values_list('task_id', flat=True))
        try:
            celery_app.control.terminate(task_ids)
            self.message_user(
                request,
                f"{len(task_ids)} task(s) was terminated successfully.",
                messages.SUCCESS,
            )
        except Exception as e:
            logger.error(
                "Error while terminating tasks: %s",
                e,
                exc_info=True,
                extra={'task_ids': task_ids}
            )
            self.message_user(
                request,
                f"Error while terminating tasks: {e}",
                messages.ERROR,
            )

    terminate_task.short_description = _("Terminate selected tasks")


admin.site.register(TaskResult, TaskResultAdmin)


class GroupResultAdmin(admin.ModelAdmin):
    """Admin-interface for results  of grouped tasks."""

    model = GroupResult
    date_hierarchy = 'date_done'
    list_display = ('group_id', 'date_done_display')
    list_filter = ('date_done',)
    readonly_fields = ('date_created_display', 'date_done_display', 'result')
    search_fields = ('group_id',)

    date_created_display = _datetime_display(
        'date_created', _('Created DateTime'))
    date_done_display = _datetime_display(
        'date_done', _('Completed DateTime'))


admin.site.register(GroupResult, GroupResultAdmin)
