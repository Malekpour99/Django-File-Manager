"""Owner-scoped file and folder reads."""

from django.db.models import QuerySet

from accounts.models import User
from .models import File, Folder


def file_list(*, user: User) -> QuerySet[File]:
    return (
        File.objects.filter(owner__user=user).select_related("owner").order_by("name")
    )


def folder_list(*, user: User) -> QuerySet[Folder]:
    return (
        Folder.objects.filter(owner__user=user).select_related("owner").order_by("name")
    )


def folder_get_by_slug(*, user: User, slug: str) -> Folder | None:
    return folder_list(user=user).filter(slug=slug).first()


def content_list(
    *, user: User, folder_slug: str | None = None
) -> tuple[QuerySet[File], QuerySet[Folder]]:
    return (
        file_list(user=user).filter(folder__slug=folder_slug),
        folder_list(user=user).filter(parent_folder__slug=folder_slug),
    )


def content_search(
    *, user: User, query: str
) -> tuple[QuerySet[File], QuerySet[Folder]]:
    return (
        file_list(user=user).filter(name__contains=query),
        folder_list(user=user).filter(name__contains=query),
    )
