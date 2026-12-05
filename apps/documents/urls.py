from django.urls import path
from .views import DocumentDeleteView, DocumentListCreateView

urlpatterns = [
    path("", DocumentListCreateView.as_view(), name="document-list-create"),
    path("<int:pk>/", DocumentDeleteView.as_view(), name="document-delete"),
]
