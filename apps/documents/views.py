from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from apps.rag.services import index_document
from .models import Document
from .serializers import DocumentSerializer

class DocumentListCreateView(generics.ListCreateAPIView):
    serializer_class = DocumentSerializer
    parser_classes = (MultiPartParser, FormParser)

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        title = serializer.validated_data.get("title") or serializer.validated_data["file"].name
        document = serializer.save(owner=request.user, title=title)

        try:
            chunks_indexed = index_document(document)
        except Exception as exc:
            return Response(
                {
                    "document": DocumentSerializer(document).data,
                    "warning": f"Uploaded, but indexing failed: {str(exc)}",
                },
                status=status.HTTP_201_CREATED,
            )

        data = DocumentSerializer(document).data
        data["chunks_indexed"] = chunks_indexed
        return Response(data, status=status.HTTP_201_CREATED)

class DocumentDeleteView(generics.DestroyAPIView):
    serializer_class = DocumentSerializer

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user)
