from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DeleteView, UpdateView

from . import selectors, services
from .models import File, Folder


def _form_service_error(form, error):
    errors = (
        error.message_dict if hasattr(error, "message_dict") else {None: error.messages}
    )
    for field, messages in errors.items():
        form.add_error(field if field in form.fields else None, messages)


class RefererRedirectMixin:
    def get_success_url(self):
        referer = self.request.META.get("HTTP_REFERER")
        if referer and url_has_allowed_host_and_scheme(
            referer, allowed_hosts={self.request.get_host()}
        ):
            return referer
        return reverse_lazy("filemanager:home")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["referer_url"] = self.get_success_url()
        return context


class ContentView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        folder_slug = self.kwargs.get("folder_slug")
        current_folder = None
        if folder_slug:
            current_folder = selectors.folder_get_by_slug(
                user=request.user, slug=folder_slug
            )
            if current_folder is None:
                raise Http404("Folder not found.")
        files, folders = selectors.content_list(
            user=request.user, folder_slug=folder_slug
        )
        context = {
            "files": files,
            "folders": folders,
            "current_folder": current_folder,
            "folder_path": "home / " + current_folder.get_nested_path()
            if current_folder
            else "home",
            "folder_slug": folder_slug,
        }
        return render(request, "filemanager/content-list.html", context)


class FileUploadView(LoginRequiredMixin, RefererRedirectMixin, CreateView):
    template_name = "filemanager/content-list.html"
    model = File
    fields = ["file", "folder"]

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["folder"].queryset = selectors.folder_list(user=self.request.user)
        return form

    def form_valid(self, form):
        try:
            self.object = services.file_create(
                user=self.request.user, **form.cleaned_data
            )
        except ValidationError as error:
            _form_service_error(form, error)
            return self.form_invalid(form)
        return HttpResponseRedirect(self.get_success_url())


class FolderCreateView(LoginRequiredMixin, RefererRedirectMixin, CreateView):
    template_name = "filemanager/content-list.html"
    model = Folder
    fields = ["name", "parent_folder"]

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["parent_folder"].queryset = selectors.folder_list(
            user=self.request.user
        )
        return form

    def form_valid(self, form):
        try:
            self.object = services.folder_create(
                user=self.request.user, **form.cleaned_data
            )
        except ValidationError as error:
            _form_service_error(form, error)
            return self.form_invalid(form)
        return HttpResponseRedirect(self.get_success_url())


class FileUpdateView(LoginRequiredMixin, RefererRedirectMixin, UpdateView):
    template_name = "filemanager/content-list.html"
    fields = ["name"]

    def get_queryset(self):
        return selectors.file_list(user=self.request.user)

    def form_valid(self, form):
        try:
            self.object = services.file_rename(
                user=self.request.user, file=self.object, **form.cleaned_data
            )
        except ValidationError as error:
            _form_service_error(form, error)
            return self.form_invalid(form)
        if self.request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"new_name": self.object.name})
        return HttpResponseRedirect(self.get_success_url())


class FolderUpdateView(LoginRequiredMixin, RefererRedirectMixin, UpdateView):
    template_name = "filemanager/content-list.html"
    fields = ["name"]

    def get_queryset(self):
        return selectors.folder_list(user=self.request.user)

    def form_valid(self, form):
        try:
            self.object = services.folder_rename(
                user=self.request.user, folder=self.object, **form.cleaned_data
            )
        except ValidationError as error:
            _form_service_error(form, error)
            return self.form_invalid(form)
        if self.request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"new_name": self.object.name})
        return HttpResponseRedirect(self.get_success_url())


class FileDeleteView(LoginRequiredMixin, RefererRedirectMixin, DeleteView):
    template_name = "filemanager/content-list.html"

    def get_queryset(self):
        return selectors.file_list(user=self.request.user)

    def form_valid(self, form):
        url = self.get_success_url()
        services.file_delete(user=self.request.user, file=self.object)
        return HttpResponseRedirect(url)


class FolderDeleteView(LoginRequiredMixin, RefererRedirectMixin, DeleteView):
    template_name = "filemanager/content-list.html"

    def get_queryset(self):
        return selectors.folder_list(user=self.request.user)

    def form_valid(self, form):
        url = self.get_success_url()
        services.folder_delete(user=self.request.user, folder=self.object)
        return HttpResponseRedirect(url)


class SearchView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        query = request.GET.get("search", "")
        files, folders = selectors.content_search(user=request.user, query=query)
        return render(
            request,
            "filemanager/search-list.html",
            {
                "search_title": f'Search results for: "{query}"',
                "files": files,
                "folders": folders,
            },
        )
