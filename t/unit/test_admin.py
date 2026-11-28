from datetime import datetime
from datetime import timezone as dt_timezone
from unittest.mock import MagicMock, patch

import pytest
from celery import uuid
from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages import constants, get_messages
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase
from django.urls import (
    clear_url_caches,
    get_resolver,
    path,
    reverse,
)
from django.utils import timezone

from django_celery_results.admin import GroupResultAdmin, TaskResultAdmin
from django_celery_results.models import GroupResult, TaskResult

DATE_CREATED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt_timezone.utc)
DATE_STARTED = datetime(2026, 1, 2, 3, 4, 6, tzinfo=dt_timezone.utc)
DATE_DONE = datetime(2026, 1, 2, 3, 4, 7, tzinfo=dt_timezone.utc)


@pytest.mark.usefixtures('depends_on_current_app')
class test_Admin(TestCase):

    def setUp(self):
        self.task_admin = TaskResultAdmin(model=TaskResult, admin_site=None)
        self.factory = RequestFactory()

    def _apply_middleware(self, request):
        SessionMiddleware(lambda req: None).process_request(request)
        MessageMiddleware(lambda req: None).process_request(request)
        request.session.save()

    def create_task_result(self):
        task_id = uuid()
        taskmeta, _ = TaskResult.objects.get_or_create(task_id=task_id)
        return taskmeta

    @patch('django_celery_results.admin.celery_app.control.terminate')
    def test_terminate_task_success(self, mock_terminate):
        # Create mock request
        request = self.factory.post('/')
        request.user = MagicMock()
        self._apply_middleware(request)

        # Create mock queryset
        tr1 = self.create_task_result()
        tr2 = self.create_task_result()
        task_id_list = [tr1.task_id, tr2.task_id]

        # Use queryset
        queryset = TaskResult.objects.filter(task_id__in=task_id_list)

        # Call the terminate_task method
        self.task_admin.terminate_task(request, queryset)

        # Verify terminate was called with the correct task IDs
        mock_terminate.assert_called_once()
        called_args = mock_terminate.call_args[0][0]
        self.assertEqual(sorted(called_args), sorted(task_id_list))

        # Verify message_user was called with the success message
        messages = list(get_messages(request))
        self.assertEqual(len(messages), 1)
        self.assertEqual(
            str(messages[0]),
            "2 task(s) was terminated successfully.")
        self.assertEqual(messages[0].level, constants.SUCCESS)

    @patch('django_celery_results.admin.celery_app.control.terminate')
    def test_terminate_task_failure(self, mock_terminate):
        # Create mock request
        request = self.factory.post('/')
        request.user = MagicMock()
        self._apply_middleware(request)

        # Create mock queryset
        tr1 = self.create_task_result()
        tr2 = self.create_task_result()
        task_id_list = [tr1.task_id, tr2.task_id]

        # Use queryset
        queryset = TaskResult.objects.filter(task_id__in=task_id_list)

        # Simulate an exception in terminate
        mock_terminate.side_effect = Exception("Termination failed")

        # Call the terminate_task method
        self.task_admin.terminate_task(request, queryset)

        # Verify terminate was called with the correct task IDs
        mock_terminate.assert_called_once()
        called_args = mock_terminate.call_args[0][0]
        self.assertEqual(sorted(called_args), sorted(task_id_list))

        # Verify message_user was called with the error message
        messages = list(get_messages(request))
        self.assertEqual(len(messages), 1)
        self.assertIn(
            "Error while terminating tasks: Termination failed",
            str(messages[0]))
        self.assertEqual(messages[0].level, constants.ERROR)


User = get_user_model()


class TaskResultAdminTests(TestCase):
    app_name = "django_celery_results"
    model = TaskResult

    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", email="admin@test.com", password="password"
        )
        self.client.login(username="admin", password="password")
        self.task_result = TaskResult.objects.create(
            task_id=uuid(), task_name="test_task"
        )

    def test_add_view(self):
        url = reverse(
            f"admin:{self.app_name}_{self.model._meta.model_name}_add"
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_change_view(self):
        url = reverse(
            f"admin:{self.app_name}_{self.model._meta.model_name}_change",
            args=[self.task_result.id],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)


class TaskResultProxyAdminTests(TaskResultAdminTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        class TaskResultProxy(TaskResult):
            class Meta:
                proxy = True
                app_label = "django_celery_results"

        cls.model = TaskResultProxy
        admin.site.register(TaskResultProxy, TaskResultAdmin)

        # The temporary registration of admin requires refreshing the URL cache
        # Otherwise, it cannot be resolved
        default_resolver = get_resolver()
        cls.ori_url_patterns_0 = default_resolver.url_patterns[0]
        get_resolver().url_patterns[0] = path("admin/", admin.site.urls)
        clear_url_caches()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()

        # Unregister the proxy model
        admin.site.unregister(cls.model)
        app_config = apps.get_app_config(cls.app_name)
        model_name = cls.model._meta.model_name
        if model_name in app_config.models:
            del app_config.models[model_name]

        # Restore the original URL patterns
        get_resolver().url_patterns[0] = cls.ori_url_patterns_0
        clear_url_caches()


class test_DatetimeDisplay(TestCase):
    """The admin shows datetimes with seconds (#403)."""

    def setUp(self):
        self.task_admin = TaskResultAdmin(TaskResult, admin.site)
        self.group_admin = GroupResultAdmin(GroupResult, admin.site)
        task = TaskResult.objects.create(task_id=uuid())
        # date_created/date_done are auto_now(_add), so set them with update.
        TaskResult.objects.filter(pk=task.pk).update(
            date_created=DATE_CREATED,
            date_started=DATE_STARTED,
            date_done=DATE_DONE,
        )
        self.task = TaskResult.objects.get(pk=task.pk)
        group = GroupResult.objects.create(group_id=uuid())
        GroupResult.objects.filter(pk=group.pk).update(
            date_created=DATE_CREATED,
            date_done=DATE_DONE,
        )
        self.group = GroupResult.objects.get(pk=group.pk)

    def test_task_result_includes_seconds(self):
        assert self.task_admin.date_created_display(self.task) == \
            '2026-01-02 03:04:05'
        assert self.task_admin.date_started_display(self.task) == \
            '2026-01-02 03:04:06'
        assert self.task_admin.date_done_display(self.task) == \
            '2026-01-02 03:04:07'

    def test_group_result_includes_seconds(self):
        assert self.group_admin.date_created_display(self.group) == \
            '2026-01-02 03:04:05'
        assert self.group_admin.date_done_display(self.group) == \
            '2026-01-02 03:04:07'

    def test_missing_value_is_empty(self):
        TaskResult.objects.filter(pk=self.task.pk).update(date_started=None)
        self.task.refresh_from_db()
        assert self.task_admin.date_started_display(self.task) is None

    def test_uses_current_timezone(self):
        with timezone.override('Europe/Malta'):
            assert self.task_admin.date_done_display(self.task) == \
                '2026-01-02 04:04:07'

    def test_columns_keep_sorting_and_labels(self):
        for model_admin, name, field in (
            (self.task_admin, 'date_created_display', 'date_created'),
            (self.task_admin, 'date_started_display', 'date_started'),
            (self.task_admin, 'date_done_display', 'date_done'),
            (self.group_admin, 'date_created_display', 'date_created'),
            (self.group_admin, 'date_done_display', 'date_done'),
        ):
            method = getattr(model_admin, name)
            assert method.admin_order_field == field
            assert method.short_description == \
                model_admin.model._meta.get_field(field).verbose_name

    def test_readonly_fields_include_display_methods(self):
        names = {'date_created_display', 'date_started_display',
                 'date_done_display'}
        assert names <= set(self.task_admin.get_readonly_fields(None))
        with patch('django_celery_results.admin.ALLOW_EDITS', True):
            assert names <= set(self.task_admin.get_readonly_fields(None))

    def test_subclass_with_raw_date_fields_allow_edits(self):
        # Subclasses whose fieldsets still name the raw date fields must keep
        # working when ALLOW_EDITS is on (they are non-editable fields).
        class CustomTaskResultAdmin(TaskResultAdmin):
            fieldsets = ((None, {'fields': (
                'task_id', 'date_created', 'date_started', 'date_done',
            )}),)

        model_admin = CustomTaskResultAdmin(TaskResult, admin.site)
        request = RequestFactory().get('/')
        request.user = MagicMock()
        with patch('django_celery_results.admin.ALLOW_EDITS', True):
            form_class = model_admin.get_form(request, self.task)
        assert 'task_id' in form_class.base_fields


class test_DatetimeDisplayViews(TestCase):
    """The admin pages render the datetimes with seconds (#403)."""

    def setUp(self):
        User.objects.create_superuser(
            username="admin", email="admin@test.com", password="password"
        )
        self.client.login(username="admin", password="password")
        task = TaskResult.objects.create(task_id=uuid())
        TaskResult.objects.filter(pk=task.pk).update(
            date_created=DATE_CREATED,
            date_started=DATE_STARTED,
            date_done=DATE_DONE,
        )
        self.task = task
        group = GroupResult.objects.create(group_id=uuid())
        GroupResult.objects.filter(pk=group.pk).update(
            date_created=DATE_CREATED,
            date_done=DATE_DONE,
        )
        self.group = group

    def _get(self, name, *args, **params):
        response = self.client.get(
            reverse(f'admin:django_celery_results_{name}', args=args), params,
        )
        assert response.status_code == 200
        return response.content.decode()

    def test_task_result_changelist(self):
        assert '2026-01-02 03:04:07' in self._get('taskresult_changelist')

    def test_task_result_changelist_sorted_by_date_done(self):
        # Column 4 is date_done_display (column 0 is the action checkbox).
        for param, expected in (('4', 'date_done'), ('-4', '-date_done')):
            response = self.client.get(
                reverse('admin:django_celery_results_taskresult_changelist'),
                {'o': param},
            )
            assert response.status_code == 200
            order_by = response.context['cl'].result_list.query.order_by
            assert order_by[0] == expected

    def test_task_result_change_view(self):
        content = self._get('taskresult_change', self.task.pk)
        assert '2026-01-02 03:04:05' in content
        assert '2026-01-02 03:04:06' in content
        assert '2026-01-02 03:04:07' in content

    def test_task_result_change_view_allow_edits(self):
        with patch('django_celery_results.admin.ALLOW_EDITS', True):
            content = self._get('taskresult_change', self.task.pk)
        assert '2026-01-02 03:04:05' in content
        assert '2026-01-02 03:04:06' in content
        assert '2026-01-02 03:04:07' in content

    def test_group_result_changelist(self):
        assert '2026-01-02 03:04:07' in self._get('groupresult_changelist')

    def test_group_result_change_view(self):
        content = self._get('groupresult_change', self.group.pk)
        assert '2026-01-02 03:04:05' in content
        assert '2026-01-02 03:04:07' in content
