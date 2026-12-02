from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import RequestFactory

from accounts.models import User
from filemanager import selectors, services, views


@pytest.fixture
def user():
    return User(pk=1, email="user@example.com")


@pytest.mark.parametrize(
    "operation,argument",
    [(services.file_delete, "file"), (services.folder_delete, "folder")],
)
def test_delete_rejects_foreign_owner_without_mutation(user, operation, argument):
    entity = SimpleNamespace(owner=SimpleNamespace(user_id=2), delete=Mock())
    with pytest.raises(PermissionDenied):
        operation(user=user, **{argument: entity})
    entity.delete.assert_not_called()


@pytest.mark.parametrize(
    "operation,argument",
    [(services.file_delete, "file"), (services.folder_delete, "folder")],
)
def test_delete_calls_model_after_ownership_check(user, operation, argument):
    entity = SimpleNamespace(owner=SimpleNamespace(user_id=user.pk), delete=Mock())
    operation(user=user, **{argument: entity})
    entity.delete.assert_called_once()


def test_file_rename_does_not_reprocess_media(user):
    file = SimpleNamespace(
        owner=SimpleNamespace(user_id=user.pk),
        name="Before",
        full_clean=Mock(),
        save=Mock(),
    )
    assert services.file_rename(user=user, file=file, name="After") is file
    assert file.name == "After"
    file.full_clean.assert_called_once_with(exclude=["file", "thumbnail"])
    file.save.assert_called_once()


def test_folder_creation_rejects_foreign_parent_before_saving(monkeypatch, user):
    monkeypatch.setattr(
        "accounts.selectors.profile_get", Mock(return_value=SimpleNamespace(pk=1))
    )
    parent = SimpleNamespace(owner=SimpleNamespace(user_id=2))
    with pytest.raises(PermissionDenied):
        services.folder_create(user=user, name="Child", parent_folder=parent)


@pytest.mark.parametrize(
    "name,model", [("file_list", selectors.File), ("folder_list", selectors.Folder)]
)
def test_lists_are_scoped_to_user(monkeypatch, user, name, model):
    query = Mock()
    filter_owned = Mock(return_value=query)
    monkeypatch.setattr(model.objects, "filter", filter_owned)
    result = getattr(selectors, name)(user=user)
    filter_owned.assert_called_once_with(owner__user=user)
    query.select_related.assert_called_once_with("owner")
    assert result is query.select_related.return_value.order_by.return_value


def test_foreign_folder_content_returns_404(monkeypatch, user):
    monkeypatch.setattr(selectors, "folder_get_by_slug", Mock(return_value=None))
    content = Mock()
    monkeypatch.setattr(selectors, "content_list", content)
    request = RequestFactory().get("/folder/private/")
    request.user = user
    with pytest.raises(Http404):
        views.ContentView.as_view()(request, folder_slug="private")
    content.assert_not_called()


def test_file_upload_endpoint_delegates_to_service(monkeypatch, user):
    instance = SimpleNamespace(name="photo.jpg")
    create = Mock(return_value=instance)
    monkeypatch.setattr(services, "file_create", create)
    request = RequestFactory().post("/upload/")
    request.user = user
    view = views.FileUploadView()
    view.setup(request)
    form = SimpleNamespace(cleaned_data={"file": "upload", "folder": None})
    response = view.form_valid(form)
    assert response.status_code == 302
    assert view.object is instance
    create.assert_called_once_with(user=user, file="upload", folder=None)


def test_ajax_rename_keeps_response_shape(monkeypatch, user):
    instance = SimpleNamespace(name="Updated")
    rename = Mock(return_value=instance)
    monkeypatch.setattr(services, "file_rename", rename)
    request = RequestFactory().post("/rename/", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
    request.user = user
    view = views.FileUpdateView()
    view.setup(request)
    view.object = instance
    response = view.form_valid(SimpleNamespace(cleaned_data={"name": "Updated"}))
    assert response.status_code == 200
    assert response.content == b'{"new_name": "Updated"}'
    rename.assert_called_once_with(user=user, file=instance, name="Updated")


def test_redirect_rejects_external_referer():
    request = RequestFactory().get("/", HTTP_REFERER="https://untrusted.example/")
    view = views.RefererRedirectMixin()
    view.request = request
    assert str(view.get_success_url()) == "/"


@pytest.mark.parametrize(
    "view_class,field",
    [(views.FileUploadView, "folder"), (views.FolderCreateView, "parent_folder")],
)
def test_creation_forms_limit_folder_choices_to_current_user(
    monkeypatch, user, view_class, field
):
    owned = selectors.Folder.objects.none()
    list_folders = Mock(return_value=owned)
    monkeypatch.setattr(selectors, "folder_list", list_folders)
    request = RequestFactory().get("/create/")
    request.user = user
    view = view_class()
    view.setup(request)
    view.object = None
    form = view.get_form()
    list_folders.assert_called_once_with(user=user)
    assert form.fields[field].queryset.query.is_empty()


def test_file_creation_rejects_foreign_folder_before_model_creation(monkeypatch, user):
    monkeypatch.setattr(
        "accounts.selectors.profile_get", Mock(return_value=SimpleNamespace(pk=1))
    )
    create = Mock()
    monkeypatch.setattr("filemanager.models.File", create)
    folder = SimpleNamespace(owner=SimpleNamespace(user_id=2))
    with pytest.raises(PermissionDenied):
        services.file_create(user=user, file=Mock(), folder=folder)
    create.assert_not_called()
